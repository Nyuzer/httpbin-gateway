import json

import httpx
import pytest

from tests.conftest import GatewayFactory
from tests.fakes import RecordingUpstream


def httpbin_post(request: httpx.Request) -> httpx.Response:
    """Mimics httpbin: a JSON body is echoed in `json`, while `form` stays empty."""
    return httpx.Response(
        200,
        json={
            "args": {},
            "data": request.content.decode(),
            "files": {},
            "form": {},
            "headers": {},
            "json": json.loads(request.content),
            "origin": "10.0.0.1",
            "url": str(request.url),
        },
    )


@pytest.mark.parametrize(
    "payload",
    [{"name": "Ivan"}, {"nested": {"list": [1, 2.5, None, True]}}, [1, 2], "text", 0, None, {}],
)
async def test_returns_sent_json_as_form_with_origin(
    gateway: GatewayFactory, payload: object
) -> None:
    # Not `json=payload`: httpx sends an empty body for `json=None`.
    body = json.dumps(payload).encode()

    async with gateway(httpbin_post) as client:
        response = await client.post(
            "/post", content=body, headers={"content-type": "application/json"}
        )

    assert response.status_code == 200
    assert response.json() == {"form": payload, "origin": "10.0.0.1"}


async def test_form_is_taken_from_upstream_response(gateway: GatewayFactory) -> None:
    upstream = RecordingUpstream(httpx.Response(200, json={"json": "echo", "origin": "10.0.0.1"}))

    async with gateway(upstream) as client:
        response = await client.post("/post", json={"sent": 1})

    assert response.json() == {"form": "echo", "origin": "10.0.0.1"}


# `curl -d` sends the second type. If it reached httpbin, `json` would come back as null.
@pytest.mark.parametrize("content_type", ["application/json", "application/x-www-form-urlencoded"])
async def test_forwards_body_unchanged_as_json(gateway: GatewayFactory, content_type: str) -> None:
    upstream = RecordingUpstream(httpx.Response(200, json={"json": {}, "origin": "10.0.0.1"}))
    body = '{ "id": 12345678901234567890,  "text": "тест" }'.encode()

    async with gateway(upstream) as client:
        response = await client.post("/post", content=body, headers={"content-type": content_type})

    assert response.status_code == 200
    [request] = upstream.requests
    assert request.method == "POST"
    assert request.url == "http://upstream.test/post"
    assert request.headers["content-type"] == "application/json"
    assert request.content == body


@pytest.mark.parametrize("body", [b"", b"{broken", b'{"a": NaN}', b'"\xff"'])
async def test_rejects_invalid_json_without_calling_upstream(
    gateway: GatewayFactory, body: bytes
) -> None:
    upstream = RecordingUpstream(httpx.Response(200, json={}))

    async with gateway(upstream) as client:
        response = await client.post(
            "/post", content=body, headers={"content-type": "application/json"}
        )

    assert response.status_code == 422
    assert upstream.requests == []
