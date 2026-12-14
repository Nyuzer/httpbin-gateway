import asyncio

import httpx
import pytest

from tests.conftest import TIMEOUT, GatewayFactory
from tests.fakes import ControlledStream, RecordingUpstream

OCTET_STREAM = {"content-type": "application/octet-stream"}


async def test_client_gets_first_bytes_before_upstream_finishes(
    live_gateway: GatewayFactory,
) -> None:
    body = ControlledStream(first=b"first", rest=b"second")
    upstream = RecordingUpstream(httpx.Response(200, headers=OCTET_STREAM, stream=body))

    async with (
        live_gateway(upstream) as client,
        asyncio.timeout(TIMEOUT),
        client.stream("GET", "/stream/11") as response,
    ):
        chunks = response.aiter_raw()
        # Upstream is still blocked here: a buffering gateway would hang until the timeout.
        assert await anext(chunks) == b"first"
        assert not body.release.is_set()

        body.release.set()
        assert b"".join([chunk async for chunk in chunks]) == b"second"

        assert response.status_code == 200
        assert response.headers["content-type"] == "application/octet-stream"
        await body.closed.wait()

    assert upstream.requests[0].url == "http://upstream.test/stream-bytes/11"


async def test_client_disconnect_closes_upstream(live_gateway: GatewayFactory) -> None:
    body = ControlledStream(first=b"first")
    upstream = RecordingUpstream(httpx.Response(200, headers=OCTET_STREAM, stream=body))

    async with live_gateway(upstream) as client, asyncio.timeout(TIMEOUT):
        async with client.stream("GET", "/stream/11") as response:
            assert await anext(response.aiter_raw()) == b"first"
            assert not body.closed.is_set()

        # The client is gone while upstream is silent: `release` is never set.
        await body.closed.wait()


async def test_upstream_failure_mid_stream_aborts_response(live_gateway: GatewayFactory) -> None:
    body = ControlledStream(first=b"first", error=httpx.ReadError("connection lost"))
    upstream = RecordingUpstream(httpx.Response(200, headers=OCTET_STREAM, stream=body))

    async with (
        live_gateway(upstream) as client,
        asyncio.timeout(TIMEOUT),
        client.stream("GET", "/stream/11") as response,
    ):
        chunks = response.aiter_raw()
        assert await anext(chunks) == b"first"
        body.release.set()
        # Status 200 is already sent, so a broken connection is the only honest signal.
        with pytest.raises(httpx.RemoteProtocolError):
            await anext(chunks)
        await body.closed.wait()


async def test_upstream_error_status_is_reported_before_streaming(gateway: GatewayFactory) -> None:
    body = ControlledStream(first=b"error page")

    async with gateway(RecordingUpstream(httpx.Response(500, stream=body))) as client:
        response = await client.get("/stream/11")

    assert response.status_code == 502
    assert body.closed.is_set()


async def test_accepts_zero_size(gateway: GatewayFactory) -> None:
    empty = httpx.Response(200, headers=OCTET_STREAM, stream=httpx.ByteStream(b""))

    async with gateway(RecordingUpstream(empty)) as client:
        response = await client.get("/stream/0")

    assert response.status_code == 200
    assert response.content == b""


@pytest.mark.parametrize("n", ["-1", "abc"])
async def test_rejects_invalid_size(gateway: GatewayFactory, n: str) -> None:
    upstream = RecordingUpstream(httpx.Response(200))

    async with gateway(upstream) as client:
        response = await client.get(f"/stream/{n}")

    assert response.status_code == 422
    assert upstream.requests == []
