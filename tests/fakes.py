import asyncio
from collections.abc import AsyncIterator, Callable

import httpx

Handler = Callable[[httpx.Request], httpx.Response]


class ControlledStream(httpx.AsyncByteStream):
    """Upstream body driven by the test: sends `first`, then waits for `release`."""

    def __init__(
        self, first: bytes, rest: bytes = b"", error: httpx.TransportError | None = None
    ) -> None:
        self._first = first
        self._rest = rest
        self._error = error
        self.release = asyncio.Event()
        self.closed = asyncio.Event()

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield self._first
        await self.release.wait()
        if self._error is not None:
            raise self._error
        yield self._rest

    async def aclose(self) -> None:
        self.closed.set()


class RecordingUpstream:
    """Fake httpbin that returns a fixed response and remembers the requests it got."""

    def __init__(self, response: httpx.Response) -> None:
        self._response = response
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self._response


def failing_upstream(error: type[httpx.TransportError]) -> Handler:
    def handler(request: httpx.Request) -> httpx.Response:
        raise error("simulated failure", request=request)

    return handler
