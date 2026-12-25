import asyncio
from pathlib import PurePath
from typing import Annotated, Any
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    Header,
    Path,
    Query,
    Request,
    Response,
    UploadFile,
    WebSocket,
)
from fastapi.requests import HTTPConnection
from starlette.websockets import WebSocketDisconnect

from app.api_docs import (
    BATCH_EXAMPLE,
    DIRECTORY_EXAMPLE,
    DISCARDED_EXAMPLE,
    RUNNING_EXAMPLE,
    VALIDATION_EXAMPLE,
    errors,
    success,
)
from app.batches import Batch
from app.config import Settings
from app.directory import DirectoryClient, DirectoryError
from app.errors import ApiError
from app.listing import HospitalFilter, find_hospitals
from app.schemas import (
    BatchResult,
    DirectoryStatus,
    HospitalPage,
    ValidationReport,
)
from app.service import BulkImportService

KEEPALIVE_SECONDS = 15
MIN_UPDATE_SECONDS = 0.1


def get_service(connection: HTTPConnection) -> BulkImportService:
    service: BulkImportService = connection.app.state.service
    return service


def get_directory(connection: HTTPConnection) -> DirectoryClient:
    directory: DirectoryClient = connection.app.state.directory
    return directory


def get_app_settings(connection: HTTPConnection) -> Settings:
    settings: Settings = connection.app.state.settings
    return settings


Service = Annotated[BulkImportService, Depends(get_service)]
Directory = Annotated[DirectoryClient, Depends(get_directory)]
AppSettings = Annotated[Settings, Depends(get_app_settings)]
CsvUpload = Annotated[UploadFile, File(description="CSV with the header name,address,phone")]
BatchId = Annotated[UUID, Path(description="The batch_id from the import response.")]
Wait = Annotated[
    bool, Query(description="Set to false to return at once and follow progress separately.")
]


bulk = APIRouter(prefix="/hospitals/bulk", tags=["Bulk import"], responses=errors("rate_limited"))
FINISHED = success(BATCH_EXAMPLE, "The import finished. Check status, because it may have failed.")
STILL_RUNNING = {
    **success(RUNNING_EXAMPLE, "The import is running. Follow the URL in the Location header."),
    "model": BatchResult,
}


async def _reply(batch: Batch, service: BulkImportService, response: Response, wait: bool) -> Any:
    if wait:
        await service.wait(batch)
    response.headers["Location"] = f"/hospitals/bulk/{batch.id}"
    response.status_code = 200 if batch.settled else 202
    return BatchResult.of(batch)


@bulk.post(
    "",
    response_model=BatchResult,
    responses={
        200: FINISHED,
        202: STILL_RUNNING,
        **errors(
            "cross_site_request",
            "upload_timeout",
            "file_too_large",
            "invalid_csv",
            "idempotency_mismatch",
            "invalid_request",
            "rate_limited",
            "too_many_running",
            "at_capacity",
        ),
    },
    summary="Import hospitals",
    description=(
        "Validates the file, creates every hospital in parallel, checks the directory holds "
        "exactly those hospitals, then activates them together. If any row is invalid, nothing "
        "is created.\n\nBy default the response arrives when the import finishes. After 90 "
        "seconds you get 202 instead, and the import carries on."
    ),
)
async def create_bulk(
    request: Request,
    file: CsvUpload,
    service: Service,
    response: Response,
    wait: Wait = True,
    idempotency_key: Annotated[
        str | None,
        Header(
            min_length=8,
            max_length=128,
            description="A unique value per file. Repeating it returns the original batch.",
        ),
    ] = None,
) -> Any:
    batch = service.submit(
        await file.read(), _clean_filename(file.filename), idempotency_key, request.state.client
    )
    return await _reply(batch, service, response, wait)


def _clean_filename(filename: str | None) -> str | None:
    name = PurePath((filename or "").replace("\\", "/")).name
    return "".join(character for character in name if character.isprintable())[:120] or None


@bulk.post(
    "/validate",
    response_model=ValidationReport,
    responses={
        200: success(VALIDATION_EXAMPLE, "The report. Check valid to see if the file can be used."),
        **errors("cross_site_request", "upload_timeout", "file_too_large", "invalid_request"),
    },
    summary="Validate a CSV",
    description=(
        "Runs every check an import would, without creating anything. Reports all problems at "
        "once, with the row, line and column of each. Warnings, such as duplicate rows, don't "
        "block an import."
    ),
)
async def validate_bulk(file: CsvUpload, service: Service, settings: AppSettings) -> Any:
    return ValidationReport.of(service.validate(await file.read()), settings.max_rows)


@bulk.get(
    "/{batch_id}",
    response_model=BatchResult,
    responses={
        200: success(RUNNING_EXAMPLE, "The batch as it is now."),
        **errors("batch_not_found", "invalid_request"),
    },
    summary="Get a batch",
    description=(
        "Returns progress while the batch runs and the full result afterwards. Batches are kept "
        "for 24 hours, or until the service restarts."
    ),
)
async def get_bulk(batch_id: BatchId, service: Service) -> Any:
    return BatchResult.of(service.get(batch_id))


@bulk.post(
    "/{batch_id}/resume",
    response_model=BatchResult,
    responses={
        200: FINISHED,
        202: STILL_RUNNING,
        **errors(
            "cross_site_request",
            "batch_not_found",
            "not_resumable",
            "invalid_request",
            "rate_limited",
            "too_many_running",
            "at_capacity",
        ),
    },
    summary="Resume a failed batch",
    description=(
        "Compares the batch with the directory, creates only the hospitals that are missing, then "
        "activates the batch. Safe to call again if it fails."
    ),
)
async def resume_bulk(
    request: Request, batch_id: BatchId, service: Service, response: Response, wait: Wait = True
) -> Any:
    return await _reply(service.resume(batch_id, request.state.client), service, response, wait)


@bulk.delete(
    "/{batch_id}",
    response_model=BatchResult,
    responses={
        200: success(DISCARDED_EXAMPLE, "The batch was discarded."),
        **errors(
            "cross_site_request",
            "batch_not_found",
            "not_discardable",
            "invalid_request",
            "directory_unavailable",
        ),
    },
    summary="Discard a failed batch",
    description=(
        "Removes any hospitals the failed batch created. Completed batches can't be discarded."
    ),
)
async def discard_bulk(batch_id: BatchId, service: Service) -> Any:
    return BatchResult.of(await service.discard(batch_id))


@bulk.websocket("/{batch_id}/ws")
async def follow_bulk(websocket: WebSocket, batch_id: UUID, service: Service) -> None:
    await websocket.accept()
    try:
        batch = service.get(batch_id)
    except ApiError as exc:
        await websocket.close(code=4404, reason=exc.code)
        return
    try:
        while True:
            version, settled = batch.version, batch.settled
            await websocket.send_text(BatchResult.json_of(batch))
            if settled:
                await websocket.close()
                return
            await asyncio.sleep(MIN_UPDATE_SECONDS)
            await batch.wait_for_change(version, KEEPALIVE_SECONDS)
    except (WebSocketDisconnect, RuntimeError):
        return


directory_routes = APIRouter(tags=["Directory"])


@directory_routes.get(
    "/hospitals",
    response_model=HospitalPage,
    responses={
        200: success(DIRECTORY_EXAMPLE, "One page of hospitals."),
        **errors("invalid_request", "rate_limited", "directory_unavailable"),
    },
    summary="List hospitals",
    description=(
        "Returns hospitals newest first. Filters combine, and apply before paging. A page past "
        "the end has no items. Results can be up to 5 seconds old."
    ),
)
async def list_hospitals(
    directory: Directory,
    page: Annotated[int, Query(ge=1, le=1_000_000, description="Page number, from 1.")] = 1,
    page_size: Annotated[int, Query(ge=1, le=100, description="Hospitals per page.")] = 20,
    q: Annotated[
        str, Query(max_length=200, description="Text in the name, address, phone or ID.")
    ] = "",
    active: Annotated[
        bool | None, Query(description="Only active, or only inactive, hospitals.")
    ] = None,
    batch_id: Annotated[UUID | None, Query(description="Only hospitals from this batch.")] = None,
) -> Any:
    try:
        hospitals = await directory.list_all()
    except DirectoryError as exc:
        raise ApiError(502, "directory_unavailable", exc.message) from exc
    return find_hospitals(hospitals, HospitalFilter(q, active, batch_id), page, page_size)


health = APIRouter(prefix="/health", tags=["Health"])


@health.get(
    "",
    summary="Check the service",
    description="Answers when this service is running. Not rate limited.",
    responses={200: success({"status": "ok"}, "The service is running.")},
)
async def live() -> dict[str, str]:
    return {"status": "ok"}


@health.get(
    "/directory",
    response_model=DirectoryStatus,
    responses={
        200: success({"status": "up"}, "The directory's status."),
        **errors("rate_limited"),
    },
    summary="Check the directory",
    description=(
        "Reports whether the Hospital Directory is up, waking or down. It sleeps when idle, and "
        "calling this starts waking it."
    ),
)
async def directory_health(connection: HTTPConnection, directory: Directory) -> Any:
    if directory.awake:
        return DirectoryStatus(status="up")
    if not directory.waking:
        connection.app.state.start_wake()
    return DirectoryStatus(status="down" if directory.last_wake_failed else "waking")
