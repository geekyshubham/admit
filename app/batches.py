import asyncio
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from uuid import UUID, uuid4

from app.csv_parser import CsvRow


class RowStatus(str, Enum):
    PENDING = "pending"
    CREATING = "creating"
    UNCONFIRMED = "unconfirmed"
    CREATED = "created"
    ACTIVATED = "created_and_activated"
    FAILED = "failed"


class BatchStatus(str, Enum):
    QUEUED = "queued"
    CONNECTING = "connecting"
    CREATING = "creating"
    VERIFYING = "verifying"
    ACTIVATING = "activating"
    COMPLETED = "completed"
    FAILED = "failed"
    DISCARDING = "discarding"
    DISCARDED = "discarded"


SETTLED = {BatchStatus.COMPLETED, BatchStatus.FAILED, BatchStatus.DISCARDED}


@dataclass
class HospitalRow:
    row: int
    name: str
    address: str
    phone: str | None
    status: RowStatus = RowStatus.PENDING
    hospital_id: int | None = None
    error: str | None = None

    @property
    def identity(self) -> tuple[str, str, str | None]:
        return self.name, self.address, self.phone

    def mark(
        self, status: RowStatus, *, hospital_id: int | None = None, error: str | None = None
    ) -> None:
        self.status = status
        self.hospital_id = hospital_id
        self.error = error


def _now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class Batch:
    rows: list[HospitalRow]
    filename: str | None = None
    owner: str = ""
    id: UUID = field(default_factory=uuid4)
    status: BatchStatus = BatchStatus.QUEUED
    message: str | None = None
    runs: int = 0
    created_at: datetime = field(default_factory=_now)
    updated_at: datetime = field(default_factory=_now)
    version: int = 0
    snapshot: tuple[tuple[int, int], str] | None = None
    _elapsed: float = 0
    _started: float | None = None
    _changed: asyncio.Event = field(default_factory=asyncio.Event)

    @classmethod
    def from_csv(cls, rows: list[CsvRow], filename: str | None, owner: str) -> "Batch":
        return cls(
            rows=[HospitalRow(r.row, r.name, r.address, r.phone) for r in rows],
            filename=filename,
            owner=owner,
        )

    @property
    def settled(self) -> bool:
        return self.status in SETTLED

    @property
    def activated(self) -> bool:
        return self.status is BatchStatus.COMPLETED

    @property
    def resumable(self) -> bool:
        return self.status is BatchStatus.FAILED

    @property
    def elapsed_seconds(self) -> float:
        running = time.monotonic() - self._started if self._started is not None else 0
        return self._elapsed + running

    def count(self, *statuses: RowStatus) -> int:
        return sum(row.status in statuses for row in self.rows)

    def begin_run(self) -> None:
        self.runs += 1
        self.message = None
        self._started = time.monotonic()
        for row in self.rows:
            if row.status is RowStatus.FAILED:
                row.mark(RowStatus.PENDING)
        self.move_to(BatchStatus.QUEUED)

    def end_run(self, status: BatchStatus, message: str | None = None) -> None:
        self._elapsed = self.elapsed_seconds
        self._started = None
        self.message = message
        self.move_to(status)

    def move_to(self, status: BatchStatus) -> None:
        self.status = status
        self.touch()

    def touch(self) -> None:
        self.version += 1
        self.updated_at = _now()
        self._changed.set()
        self._changed = asyncio.Event()

    async def wait_for_change(self, seen_version: int, timeout: float) -> None:
        if self.version != seen_version:
            return
        try:
            await asyncio.wait_for(self._changed.wait(), timeout)
        except asyncio.TimeoutError:
            return


class BatchStore:
    """In-memory batch storage with a time limit and a size cap."""

    def __init__(self, ttl_seconds: float, max_batches: int) -> None:
        self._ttl = ttl_seconds
        self._max = max_batches
        self._batches: OrderedDict[UUID, tuple[float, Batch]] = OrderedDict()
        self._idempotency: dict[str, tuple[str, UUID]] = {}

    def add(self, batch: Batch, idempotency: tuple[str, str] | None = None) -> None:
        self._evict()
        self._batches[batch.id] = (time.monotonic(), batch)
        if idempotency:
            key, fingerprint = idempotency
            self._idempotency[key] = (fingerprint, batch.id)

    def get(self, batch_id: UUID) -> Batch | None:
        entry = self._batches.get(batch_id)
        if entry is None or self._expired(*entry):
            return None
        return entry[1]

    def find_submission(self, key: str) -> tuple[str, Batch] | None:
        entry = self._idempotency.get(key)
        batch = self.get(entry[1]) if entry else None
        return (entry[0], batch) if entry and batch else None

    def active(self) -> list[Batch]:
        return [batch for _, batch in self._batches.values() if not batch.settled]

    def _expired(self, added: float, batch: Batch) -> bool:
        return batch.settled and time.monotonic() - added > self._ttl

    def _evict(self) -> None:
        for batch_id, entry in list(self._batches.items()):
            over_capacity = len(self._batches) >= self._max and entry[1].settled
            if self._expired(*entry) or over_capacity:
                del self._batches[batch_id]
        self._idempotency = {
            key: value for key, value in self._idempotency.items() if value[1] in self._batches
        }
