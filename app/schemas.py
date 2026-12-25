from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.batches import Batch, BatchStatus, RowStatus
from app.csv_parser import ParsedCsv


class HospitalResult(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    row: int = Field(description="Position in the file, counting hospitals from 1.")
    hospital_id: int | None = Field(description="ID assigned by the Hospital Directory.")
    name: str = Field(description="Name from the file.")
    status: RowStatus = Field(
        description="Where this hospital is, from pending to created_and_activated."
    )
    error: str | None = Field(default=None, description="Why it wasn't created.")


class BatchResult(BaseModel):
    batch_id: UUID = Field(description="Use this to follow, resume or discard the batch.")
    total_hospitals: int = Field(description="Hospitals in the file.")
    processed_hospitals: int = Field(description="Hospitals created in the directory.")
    failed_hospitals: int = Field(description="Hospitals that couldn't be created.")
    processing_time_seconds: float = Field(description="Time spent working, across every run.")
    batch_activated: bool = Field(description="True once every hospital is active.")
    status: BatchStatus = Field(description="Where the batch is, from queued to completed.")
    resumable: bool = Field(description="True when resume or discard will work.")
    message: str | None = Field(description="What went wrong, if anything did.")
    filename: str | None = Field(description="Name of the uploaded file.")
    created_at: datetime = Field(description="When the import was submitted.")
    updated_at: datetime = Field(description="When anything last changed.")
    hospitals: list[HospitalResult] = Field(description="One result per row, in file order.")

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

    @classmethod
    def json_of(cls, batch: Batch) -> str:
        key = (batch.version, int(batch.elapsed_seconds * 10))
        if batch.snapshot is None or batch.snapshot[0] != key:
            batch.snapshot = (key, cls.of(batch).model_dump_json())
        return batch.snapshot[1]


class CsvRowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    row: int = Field(description="Position in the file, counting hospitals from 1.")
    line: int = Field(description="Line in the file, counting from 1.")
    name: str
    address: str
    phone: str | None


class IssueOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str = Field(description="Stable identifier for the rule.")
    message: str = Field(description="What to change.")
    row: int | None = Field(description="Row it applies to. Empty for the whole file.")
    line: int | None
    column: str | None = Field(description="name, address or phone.")


class ValidationReport(BaseModel):
    valid: bool = Field(description="True when the file can be imported.")
    total_rows: int = Field(description="Hospitals found in the file.")
    max_rows: int = Field(description="Most hospitals one file can hold.")
    rows: list[CsvRowOut] = Field(description="Rows as read, up to the first 100.")
    errors: list[IssueOut] = Field(description="Problems that block an import.")
    warnings: list[IssueOut] = Field(description="Things to check that don't block an import.")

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
    creation_batch_id: UUID | None = Field(default=None, description="Batch that created it.")
    active: bool = Field(default=True, description="False until its batch is activated.")
    created_at: datetime | None = None


class HospitalPage(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    items: list[Hospital] = Field(description="Hospitals on this page.")
    page: int = Field(description="This page.")
    page_size: int = Field(description="Most hospitals per page.")
    total: int = Field(description="Hospitals matching the filters, across every page.")
    pages: int = Field(description="Number of pages.")


class ErrorDetail(BaseModel):
    code: str = Field(description="Stable identifier. Branch on this, not on message.")
    message: str = Field(description="What happened, in plain words.")
    request_id: str | None = Field(description="Matches the X-Request-ID header.")
    details: list[dict[str, object]] = Field(description="Individual problems, if any.")


class ErrorResponse(BaseModel):
    error: ErrorDetail


class DirectoryStatus(BaseModel):
    status: str = Field(description="One of up, waking or down.")
