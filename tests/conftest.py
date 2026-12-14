import asyncio
import socket
from collections.abc import AsyncGenerator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager

import httpx
import pytest
import uvicorn
from pydantic import HttpUrl

from app.config import Settings
from app.main import create_app
from tests.fakes import Handler

# Timeouts differ from the defaults, so a hardcoded value in the gateway can't go unnoticed.
SETTINGS = Settings(
    upstream_url=HttpUrl("http://upstream.test"), connect_timeout=1.5, read_timeout=7.5
)
TIMEOUT = 3

GatewayFactory = Callable[[Handler], AbstractAsyncContextManager[httpx.AsyncClient]]


@pytest.fixture
def gateway() -> GatewayFactory:
    """In-process gateway. Fast, but buffers responses, so it can't prove streaming."""

    @asynccontextmanager
    async def start(handler: Handler) -> AsyncGenerator[httpx.AsyncClient, None]:
        app = create_app(SETTINGS, httpx.MockTransport(handler))
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://gateway.test"
            ) as client,
            asyncio.timeout(TIMEOUT),
        ):
            yield client

    return start


@pytest.fixture
def live_gateway() -> GatewayFactory:
    """Gateway behind a real uvicorn server and a real TCP socket."""

    @asynccontextmanager
    async def start(handler: Handler) -> AsyncGenerator[httpx.AsyncClient, None]:
        app = create_app(SETTINGS, httpx.MockTransport(handler))
        server = uvicorn.Server(
            # Without a limit, shutdown waits forever for a response the gateway failed to stop.
            uvicorn.Config(app, log_level="critical", timeout_graceful_shutdown=1)
        )
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
            serving = asyncio.create_task(server.serve(sockets=[sock]))
            try:
                async with asyncio.timeout(TIMEOUT):
                    while not server.started:  # noqa: ASYNC110 - uvicorn exposes no event
                        await asyncio.sleep(0.01)
                async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}") as client:
                    yield client
            finally:
                server.should_exit = True
                await serving

    return start
