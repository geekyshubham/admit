from pathlib import PurePath
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, File, Header, Query, Response, UploadFile, WebSocket
from fastapi.requests import HTTPConnection
from starlette.websockets import WebSocketDisconnect

from app.batches import Batch
from app.config import Settings
from app.directory import DirectoryClient, DirectoryError
from app.errors import ApiError
from app.listing import HospitalFilter, find_hospitals
from app.schemas import (
    BatchResult,
    DirectoryStatus,
    ErrorResponse,
    HospitalPage,
    ValidationReport,
)
from app.service import BulkImportService

KEEPALIVE_SECONDS = 15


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
Wait = Annotated[
    bool, Query(description="Set to false to return at once and follow progress separately.")
]


def _errors(*codes: int) -> dict[int | str, dict[str, Any]]:
    return {code: {"model": ErrorResponse} for code in codes}


bulk = APIRouter(prefix="/hospitals/bulk", tags=["Bulk import"], responses=_errors(429))


async def _reply(batch: Batch, service: BulkImportService, response: Response, wait: bool) -> Any:
    if wait:
        await service.wait(batch)
    response.headers["Location"] = f"/hospitals/bulk/{batch.id}"
    response.status_code = 200 if batch.settled else 202
    return BatchResult.of(batch)


@bulk.post(
    "",
    response_model=BatchResult,
    responses={202: {"model": BatchResult}, **_errors(413, 422, 503)},
    summary="Import hospitals from a CSV file",
)
async def create_bulk(
    file: CsvUpload,
    service: Service,
    response: Response,
    wait: Wait = True,
    idempotency_key: Annotated[str | None, Header(min_length=8, max_length=128)] = None,
) -> Any:
    filename = PurePath(file.filename).name[:120] if file.filename else None
    batch = service.submit(await file.read(), filename, idempotency_key)
    return await _reply(batch, service, response, wait)


@bulk.post(
    "/validate",
    response_model=ValidationReport,
    responses=_errors(413),
    summary="Check a CSV file without importing it",
)
async def validate_bulk(file: CsvUpload, service: Service, settings: AppSettings) -> Any:
    return ValidationReport.of(service.validate(await file.read()), settings.max_rows)


@bulk.get(
    "/{batch_id}",
    response_model=BatchResult,
    responses=_errors(404),
    summary="Get a batch's progress and results",
)
async def get_bulk(batch_id: UUID, service: Service, response: Response) -> Any:
    response.headers["Cache-Control"] = "no-store"
    return BatchResult.of(service.get(batch_id))


@bulk.post(
    "/{batch_id}/resume",
    response_model=BatchResult,
    responses={202: {"model": BatchResult}, **_errors(404, 409, 503)},
    summary="Resume a failed batch",
)
async def resume_bulk(
    batch_id: UUID, service: Service, response: Response, wait: Wait = True
) -> Any:
    return await _reply(service.resume(batch_id), service, response, wait)


@bulk.delete(
    "/{batch_id}",
    response_model=BatchResult,
    responses=_errors(404, 409, 502),
    summary="Discard a failed batch and remove its hospitals",
)
async def discard_bulk(batch_id: UUID, service: Service) -> Any:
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
            await websocket.send_text(BatchResult.of(batch).model_dump_json())
            if settled:
                await websocket.close()
                return
            await batch.wait_for_change(version, KEEPALIVE_SECONDS)
    except (WebSocketDisconnect, RuntimeError):
        return


directory_routes = APIRouter(tags=["Directory"])


@directory_routes.get(
    "/hospitals",
    response_model=HospitalPage,
    responses=_errors(422, 429, 502),
    summary="List hospitals in the directory, newest first",
)
async def list_hospitals(
    directory: Directory,
    page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    q: Annotated[
        str, Query(max_length=200, description="Text in the name, address, phone or ID.")
    ] = "",
    active: bool | None = None,
    batch_id: UUID | None = None,
) -> Any:
    try:
        hospitals = await directory.list_all()
    except DirectoryError as exc:
        raise ApiError(502, "directory_unavailable", exc.message) from exc
    return find_hospitals(hospitals, HospitalFilter(q, active, batch_id), page, page_size)


health = APIRouter(prefix="/health", tags=["Health"])


@health.get("", summary="Check that this service is running")
async def live() -> dict[str, str]:
    return {"status": "ok"}


@health.get(
    "/directory",
    response_model=DirectoryStatus,
    summary="Check the Hospital Directory, waking it if it is asleep",
)
async def directory_health(connection: HTTPConnection, directory: Directory) -> Any:
    if directory.awake:
        return DirectoryStatus(status="up")
    if not directory.waking:
        connection.app.state.start_wake()
    return DirectoryStatus(status="down" if directory.last_wake_failed else "waking")
