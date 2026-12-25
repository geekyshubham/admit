import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.responses import Response

from app.config import Settings, get_settings
from app.directory import DirectoryClient, DirectoryError
from app.errors import install_error_handlers
from app.middleware import BodyLimitMiddleware, RateLimitMiddleware, RequestContextMiddleware
from app.observability import configure_logging
from app.rate_limit import TokenBucketLimiter
from app.routes import bulk, directory_routes, health
from app.service import BulkImportService

STATIC_DIR = Path(__file__).parent / "static"
MULTIPART_OVERHEAD_BYTES = 4096


class RevalidatedStaticFiles(StaticFiles):
    def file_response(self, *args: Any, **kwargs: Any) -> Response:
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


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
    )
    install_error_handlers(app)
    app.include_router(bulk)
    app.include_router(directory_routes)
    app.include_router(health)

    app.add_middleware(GZipMiddleware, minimum_size=1024)
    app.add_middleware(
        BodyLimitMiddleware, max_bytes=settings.max_upload_bytes + MULTIPART_OVERHEAD_BYTES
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
    app.add_middleware(RequestContextMiddleware)

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})

    app.mount("/static", RevalidatedStaticFiles(directory=STATIC_DIR), name="static")
    return app


app = create_app()
