import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

import httpx
from fastapi import FastAPI
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import HTMLResponse, RedirectResponse

from app.api_docs import DESCRIPTION, TAGS, extensions
from app.config import Settings, get_settings
from app.directory import DirectoryClient, DirectoryError
from app.errors import install_error_handlers
from app.middleware import (
    BodyLimitMiddleware,
    RateLimitMiddleware,
    RequestContextMiddleware,
    SameOriginMiddleware,
)
from app.observability import configure_logging
from app.rate_limit import TokenBucketLimiter
from app.routes import bulk, directory_routes, health
from app.schemas import ErrorResponse
from app.service import BulkImportService
from app.static_files import STATIC_DIR, VersionedStaticFiles, render_index

MULTIPART_OVERHEAD_BYTES = 4096


def create_app(
    settings: Settings | None = None, transport: httpx.AsyncBaseTransport | None = None
) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        directory = DirectoryClient(settings, transport)
        service = BulkImportService(settings, directory)
        wake_task: asyncio.Task[None] | None = None

        async def wake() -> None:
            with suppress(DirectoryError):
                await directory.wake()

        def start_wake() -> None:
            nonlocal wake_task
            if wake_task is None or wake_task.done():
                wake_task = asyncio.create_task(wake())

        app.state.settings = settings
        app.state.directory = directory
        app.state.service = service
        app.state.start_wake = start_wake
        yield
        if wake_task:
            wake_task.cancel()
        await service.shutdown()
        await directory.close()

    app = FastAPI(
        title="Admit",
        summary="Bulk CSV import for the Hospital Directory API",
        version="1.0.0",
        lifespan=lifespan,
        description=DESCRIPTION,
        openapi_tags=TAGS,
        docs_url=None,
        redoc_url=None,
        responses={500: {"model": ErrorResponse, "description": "An unexpected fault."}},
    )
    install_error_handlers(app)
    app.include_router(bulk)
    app.include_router(directory_routes)
    app.include_router(health)

    app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=6)
    app.add_middleware(
        BodyLimitMiddleware,
        max_bytes=settings.max_upload_bytes + MULTIPART_OVERHEAD_BYTES,
        timeout_seconds=settings.upload_timeout_seconds,
    )
    app.add_middleware(
        RateLimitMiddleware,
        limiter=TokenBucketLimiter(
            {
                "import": settings.rate_limit_import_per_minute,
                "validate": settings.rate_limit_validate_per_minute,
                "read": settings.rate_limit_read_per_minute,
            }
        ),
        client_ip_header=settings.client_ip_header,
    )
    app.add_middleware(SameOriginMiddleware)
    app.add_middleware(RequestContextMiddleware)

    @app.get("/", include_in_schema=False)
    async def index() -> HTMLResponse:
        return HTMLResponse(render_index(), headers={"Cache-Control": "no-cache"})

    @app.get("/docs", include_in_schema=False)
    async def docs() -> RedirectResponse:
        return RedirectResponse("/#/api")

    app.mount("/static", VersionedStaticFiles(directory=STATIC_DIR), name="static")
    app.openapi_schema = {**app.openapi(), **extensions(settings)}
    return app


app = create_app()
