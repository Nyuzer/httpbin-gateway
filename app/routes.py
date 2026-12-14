import re
from collections.abc import AsyncGenerator
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Path, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic_core import from_json

from app.schemas import ErrorResponse, GetResponse, PostResponse
from app.upstream import UpstreamClient

SO_WORD = re.compile(r"\bso\b")

# The body is read manually, so Swagger needs to be told about it.
ANY_JSON_BODY: dict[str, Any] = {
    "requestBody": {"required": True, "content": {"application/json": {"schema": {}}}}
}

router = APIRouter(
    responses={
        502: {"model": ErrorResponse, "description": "Upstream is unavailable or broken"},
        504: {"model": ErrorResponse, "description": "Upstream timed out"},
    }
)


def get_upstream(request: Request) -> UpstreamClient:
    return request.app.state.upstream


Upstream = Annotated[UpstreamClient, Depends(get_upstream)]


async def read_json_body(request: Request) -> bytes:
    """Check that the body is valid JSON, but return the original bytes to forward as is."""
    body = await request.body()
    try:
        from_json(body, allow_inf_nan=False)
    except ValueError as exc:
        raise HTTPException(422, "Request body must be valid JSON") from exc
    return body


async def open_byte_stream(
    n: Annotated[int, Path(ge=0)], upstream: Upstream
) -> AsyncGenerator[httpx.Response, None]:
    """Keep the upstream response open while we stream it.

    FastAPI leaves this block after the response ends, whatever the reason: all bytes
    were sent, the client disconnected or upstream failed. Upstream is closed in each case.
    """
    async with upstream.stream_bytes(n) as response:
        yield response


@router.get("/get")
async def proxy_get(request: Request, upstream: Upstream) -> GetResponse:
    return await upstream.get(request.query_params.multi_items())


@router.post("/post", openapi_extra=ANY_JSON_BODY)
async def proxy_post(
    body: Annotated[bytes, Depends(read_json_body)], upstream: Upstream
) -> PostResponse:
    return await upstream.post(body)


@router.get("/html", response_class=HTMLResponse)
async def proxy_html(upstream: Upstream) -> HTMLResponse:
    page = await upstream.html()
    return HTMLResponse(SO_WORD.sub("#so#", page))


@router.get("/stream/{n}", response_class=StreamingResponse)
async def proxy_stream(
    upstream_response: Annotated[httpx.Response, Depends(open_byte_stream)],
) -> StreamingResponse:
    return StreamingResponse(upstream_response.aiter_bytes(), media_type="application/octet-stream")
