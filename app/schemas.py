from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.batches import Batch, BatchStatus, RowStatus
from app.csv_parser import ParsedCsv


class HospitalResult(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    row: int = Field(description="Position in the file, counting hospitals from 1.")
    hospital_id: int | None = Field(description="ID assigned by the Hospital Directory.")
    name: str
    status: RowStatus
    error: str | None = None


class BatchResult(BaseModel):
    batch_id: UUID
    total_hospitals: int
    processed_hospitals: int = Field(description="Hospitals created in the directory.")
    failed_hospitals: int
    processing_time_seconds: float
    batch_activated: bool
    status: BatchStatus
    resumable: bool
    message: str | None
    filename: str | None
    created_at: datetime
    updated_at: datetime
    hospitals: list[HospitalResult]

    @classmethod
    def of(cls, batch: Batch) -> "BatchResult":
        return cls(
            batch_id=batch.id,
            total_hospitals=len(batch.rows),
            processed_hospitals=batch.count(RowStatus.CREATED, RowStatus.ACTIVATED),
            failed_hospitals=batch.count(RowStatus.FAILED),
            processing_time_seconds=round(batch.elapsed_seconds, 2),
            batch_activated=batch.activated,
            status=batch.status,
            resumable=batch.resumable,
            message=batch.message,
            filename=batch.filename,
            created_at=batch.created_at,
            updated_at=batch.updated_at,
            hospitals=[HospitalResult.model_validate(row) for row in batch.rows],
        )


class CsvRowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    row: int
    line: int
    name: str
    address: str
    phone: str | None


class IssueOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    message: str
    row: int | None
    line: int | None
    column: str | None


class ValidationReport(BaseModel):
    valid: bool
    total_rows: int
    max_rows: int
    rows: list[CsvRowOut]
    errors: list[IssueOut]
    warnings: list[IssueOut]

    @classmethod
    def of(cls, parsed: ParsedCsv, max_rows: int) -> "ValidationReport":
        return cls(
            valid=parsed.valid,
            total_rows=parsed.total_rows,
            max_rows=max_rows,
            rows=[CsvRowOut.model_validate(row) for row in parsed.rows],
            errors=[IssueOut.model_validate(issue) for issue in parsed.errors],
            warnings=[IssueOut.model_validate(issue) for issue in parsed.warnings],
        )


class Hospital(BaseModel):
    id: int
    name: str
    address: str
    phone: str | None = None
    creation_batch_id: UUID | None = None
    active: bool = True
    created_at: datetime | None = None


class HospitalPage(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    items: list[Hospital]
    page: int
    page_size: int
    total: int = Field(description="Hospitals matching the filters, across every page.")
    pages: int


class ErrorDetail(BaseModel):
    code: str
    message: str
    request_id: str | None
    details: list[dict[str, object]]


class ErrorResponse(BaseModel):
    error: ErrorDetail


class DirectoryStatus(BaseModel):
    status: str = Field(description="One of up, waking or down.")
