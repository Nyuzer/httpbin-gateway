import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.config import Settings
from app.routes import router
from app.schemas import ErrorResponse
from app.upstream import UpstreamClient, UpstreamError

logger = logging.getLogger(__name__)


def create_app(
    settings: Settings | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    """Build the application. Tests pass `transport` to replace the network."""
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
        # One client for the whole app: requests share its connection pool.
        async with httpx.AsyncClient(
            base_url=str(settings.upstream_url),
            timeout=httpx.Timeout(settings.read_timeout, connect=settings.connect_timeout),
            transport=transport,
        ) as http:
            app.state.upstream = UpstreamClient(http)
            yield

    app = FastAPI(title="httpbin gateway", lifespan=lifespan)
    app.include_router(router)

    @app.exception_handler(UpstreamError)
    async def handle_upstream_error(request: Request, exc: UpstreamError) -> JSONResponse:
        logger.warning("%s %s failed: %r", request.method, request.url.path, exc.__cause__)
        return JSONResponse(ErrorResponse(detail=exc.detail).model_dump(), exc.status_code)

    return app
