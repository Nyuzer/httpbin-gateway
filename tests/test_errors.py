import httpx
import pytest
from pydantic import HttpUrl

from app.config import Settings
from app.main import create_app
from tests.conftest import SETTINGS, GatewayFactory
from tests.fakes import RecordingUpstream, failing_upstream

ENDPOINTS = [("GET", "/get"), ("POST", "/post"), ("GET", "/html"), ("GET", "/stream/10")]

all_endpoints = pytest.mark.parametrize(("method", "path"), ENDPOINTS)


async def call(client: httpx.AsyncClient, method: str, path: str) -> httpx.Response:
    return await client.request(method, path, json={} if method == "POST" else None)


@all_endpoints
@pytest.mark.parametrize(
    ("error", "status"),
    [
        (httpx.ConnectError, 502),
        (httpx.ReadError, 502),
        (httpx.RemoteProtocolError, 502),
        (httpx.ConnectTimeout, 504),
        (httpx.ReadTimeout, 504),
    ],
)
async def test_transport_failure(
    gateway: GatewayFactory,
    method: str,
    path: str,
    error: type[httpx.TransportError],
    status: int,
) -> None:
    async with gateway(failing_upstream(error)) as client:
        response = await call(client, method, path)

    assert response.status_code == status
    assert response.headers["content-type"] == "application/json"
    assert response.json()["detail"]


@all_endpoints
@pytest.mark.parametrize("upstream_status", [302, 404, 429, 500, 503])
async def test_upstream_error_status_becomes_502(
    gateway: GatewayFactory, method: str, path: str, upstream_status: int
) -> None:
    async with gateway(RecordingUpstream(httpx.Response(upstream_status))) as client:
        response = await call(client, method, path)

    assert response.status_code == 502


@pytest.mark.parametrize(("method", "path"), [("GET", "/get"), ("POST", "/post")])
@pytest.mark.parametrize(
    "body",
    [b"<html>not json</html>", b"", b"[]", b'{"unexpected": 1}', b'{"origin": "\xff"}'],
)
async def test_malformed_upstream_json_becomes_502(
    gateway: GatewayFactory, method: str, path: str, body: bytes
) -> None:
    async with gateway(RecordingUpstream(httpx.Response(200, content=body))) as client:
        response = await call(client, method, path)

    assert response.status_code == 502


@pytest.mark.parametrize(("method", "path"), [("GET", "/get"), ("POST", "/post"), ("GET", "/html")])
async def test_corrupt_compressed_body_becomes_502(
    gateway: GatewayFactory, method: str, path: str
) -> None:
    # `stream` instead of `content`: httpx.Response would decode `content` right here.
    corrupt = httpx.Response(
        200, headers={"content-encoding": "gzip"}, stream=httpx.ByteStream(b"not gzip")
    )

    async with gateway(RecordingUpstream(corrupt)) as client:
        response = await call(client, method, path)

    assert response.status_code == 502


@all_endpoints
async def test_really_unreachable_upstream(unused_tcp_port: int, method: str, path: str) -> None:
    """No mocks: nothing listens on this port."""
    # Windows takes about 2 s to refuse a local connection, so don't wait for it.
    settings = Settings(
        upstream_url=HttpUrl(f"http://127.0.0.1:{unused_tcp_port}"), connect_timeout=0.5
    )
    app = create_app(settings)
    transport = httpx.ASGITransport(app=app)

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=transport, base_url="http://gateway.test") as client,
    ):
        response = await call(client, method, path)

    assert response.status_code in {502, 504}


@all_endpoints
async def test_timeouts_are_applied(gateway: GatewayFactory, method: str, path: str) -> None:
    upstream = RecordingUpstream(httpx.Response(500))

    async with gateway(upstream) as client:
        response = await call(client, method, path)

    assert response.status_code == 502
    timeout = upstream.requests[0].extensions["timeout"]
    assert timeout["connect"] == SETTINGS.connect_timeout
    assert timeout["read"] == SETTINGS.read_timeout
    assert all(timeout.values())
