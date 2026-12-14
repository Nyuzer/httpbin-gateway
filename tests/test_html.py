import gzip

import httpx
import pytest

from tests.conftest import GatewayFactory
from tests.fakes import RecordingUpstream


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("<p>and so it was</p>", "<p>and #so# it was</p>"),
        ("<p>so</p>", "<p>#so#</p>"),
        ("<p>so, so; so.</p>", "<p>#so#, #so#; #so#.</p>"),
        ("<p>also some person</p>", "<p>also some person</p>"),
        ("<p>So SO</p>", "<p>So SO</p>"),
    ],
)
async def test_replaces_only_whole_word(
    gateway: GatewayFactory, source: str, expected: str
) -> None:
    async with gateway(RecordingUpstream(httpx.Response(200, html=source))) as client:
        response = await client.get("/html")

    assert response.status_code == 200
    assert response.text == expected


async def test_headers_match_modified_body(gateway: GatewayFactory) -> None:
    # Upstream's length and encoding describe its own body, not the one the client gets.
    page = httpx.Response(
        200,
        content=gzip.compress("<p>so — так</p>".encode()),
        headers={"content-type": "text/html; charset=utf-8", "content-encoding": "gzip"},
    )
    upstream = RecordingUpstream(page)

    async with gateway(upstream) as client:
        response = await client.get("/html")

    assert response.status_code == 200
    assert upstream.requests[0].url == "http://upstream.test/html"
    assert response.headers["content-type"] == "text/html; charset=utf-8"
    assert "content-encoding" not in response.headers
    assert int(response.headers["content-length"]) == len("<p>#so# — так</p>".encode())


async def test_decodes_upstream_charset(gateway: GatewayFactory) -> None:
    page = httpx.Response(
        200,
        content="<p>так so</p>".encode("cp1251"),
        headers={"content-type": "text/html; charset=windows-1251"},
    )

    async with gateway(RecordingUpstream(page)) as client:
        response = await client.get("/html")

    assert response.text == "<p>так #so#</p>"


async def test_undecodable_page_becomes_502(gateway: GatewayFactory) -> None:
    # UTF-16 requires a byte order mark, and this body has none.
    page = httpx.Response(
        200, content=b"<p>so</p>", headers={"content-type": "text/html; charset=utf-16"}
    )

    async with gateway(RecordingUpstream(page)) as client:
        response = await client.get("/html")

    assert response.status_code == 502
