import httpx

from tests.conftest import GatewayFactory
from tests.fakes import RecordingUpstream

HTTPBIN_GET = {
    "args": {"foo": "bar"},
    "headers": {"Host": "upstream.test"},
    "origin": "10.0.0.1",
    "url": "http://upstream.test/get?foo=bar",
}


async def test_returns_upstream_json_with_patched_flag(gateway: GatewayFactory) -> None:
    async with gateway(RecordingUpstream(httpx.Response(200, json=HTTPBIN_GET))) as client:
        response = await client.get("/get", params={"foo": "bar"})

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert response.json() == {**HTTPBIN_GET, "patched": True}


async def test_forwards_query_including_repeated_and_empty_params(gateway: GatewayFactory) -> None:
    upstream = RecordingUpstream(httpx.Response(200, json=HTTPBIN_GET))

    async with gateway(upstream) as client:
        response = await client.get("/get?a=1&a=2&empty=&text=%D1%82%D0%B5%D1%81%D1%82%20%26")

    assert response.status_code == 200
    [request] = upstream.requests
    assert request.method == "GET"
    assert request.url.copy_with(query=None) == "http://upstream.test/get"
    assert request.url.params.multi_items() == [
        ("a", "1"),
        ("a", "2"),
        ("empty", ""),
        ("text", "тест &"),
    ]


async def test_keeps_repeated_params_in_response(gateway: GatewayFactory) -> None:
    body = {**HTTPBIN_GET, "args": {"a": ["1", "2"]}}

    async with gateway(RecordingUpstream(httpx.Response(200, json=body))) as client:
        response = await client.get("/get?a=1&a=2")

    assert response.status_code == 200
    assert response.json()["args"] == {"a": ["1", "2"]}


async def test_too_long_query_is_a_client_error(gateway: GatewayFactory) -> None:
    upstream = RecordingUpstream(httpx.Response(200, json=HTTPBIN_GET))

    async with gateway(upstream) as client:
        # Each ":" grows to "%3A" when httpx re-encodes it, which exceeds the httpx URL limit.
        response = await client.get("/get?a=" + ":" * 30_000)

    assert response.status_code == 414
    assert upstream.requests == []
