from collections.abc import AsyncGenerator
from contextlib import AbstractAsyncContextManager, asynccontextmanager

import httpx
from pydantic import BaseModel, ValidationError

from app.schemas import GetResponse, PostResponse


class UpstreamError(Exception):
    """Upstream is unreachable or returned something we can't use."""

    status_code = 502
    detail = "Upstream is unavailable or returned an invalid response"


class UpstreamTimeoutError(UpstreamError):
    """Upstream did not answer in time."""

    status_code = 504
    detail = "Upstream did not respond in time"


class QueryTooLongError(UpstreamError):
    """The client's query doesn't fit into a URL, so upstream was never called."""

    status_code = 414
    detail = "Query string is too long"


class UpstreamClient:
    """All communication with httpbin. Raises only UpstreamError, never httpx errors."""

    def __init__(self, http: httpx.AsyncClient) -> None:
        self._http = http

    async def get(self, params: list[tuple[str, str]]) -> GetResponse:
        try:
            request = self._http.build_request("GET", "/get", params=tuple(params))
        except httpx.InvalidURL as exc:
            raise QueryTooLongError from exc
        return _parse(GetResponse, await self._fetch(request))

    async def post(self, body: bytes) -> PostResponse:
        request = self._http.build_request(
            "POST", "/post", content=body, headers={"content-type": "application/json"}
        )
        return _parse(PostResponse, await self._fetch(request))

    async def html(self) -> str:
        response = await self._fetch(self._http.build_request("GET", "/html"))
        try:
            return response.text
        except UnicodeError as exc:
            raise UpstreamError from exc

    def stream_bytes(self, n: int) -> AbstractAsyncContextManager[httpx.Response]:
        return self._open(self._http.build_request("GET", f"/stream-bytes/{n}"))

    async def _fetch(self, request: httpx.Request) -> httpx.Response:
        async with self._open(request) as response:
            await response.aread()
            return response

    @asynccontextmanager
    async def _open(self, request: httpx.Request) -> AsyncGenerator[httpx.Response, None]:
        """Yield a successful response with an unread body and always close it on exit."""
        try:
            response = await self._http.send(request, stream=True)
            try:
                response.raise_for_status()
                yield response
            finally:
                await response.aclose()
        except httpx.TimeoutException as exc:
            raise UpstreamTimeoutError from exc
        except httpx.HTTPError as exc:
            raise UpstreamError from exc


def _parse[T: BaseModel](model: type[T], response: httpx.Response) -> T:
    try:
        return model.model_validate_json(response.content)
    except ValidationError as exc:
        raise UpstreamError from exc
