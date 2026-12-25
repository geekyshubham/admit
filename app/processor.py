import asyncio
import logging
from collections import defaultdict
from typing import Any

from app.batches import Batch, BatchStatus, HospitalRow, RowStatus
from app.config import Settings
from app.directory import DirectoryClient, DirectoryError, Failure

logger = logging.getLogger(__name__)


class BatchProcessor:
    """Creates every hospital in a batch, verifies them, then activates the batch."""

    def __init__(self, directory: DirectoryClient, settings: Settings) -> None:
        self._directory = directory
        self._settings = settings

    async def run(self, batch: Batch) -> None:
        try:
            batch.move_to(BatchStatus.CONNECTING)
            await self._directory.wake()
            await self._create_missing(batch)
            failed = batch.count(RowStatus.FAILED)
            if failed:
                noun = "hospital wasn't" if failed == 1 else "hospitals weren't"
                batch.end_run(
                    BatchStatus.FAILED,
                    f"{failed} {noun} created, so the batch hasn't been activated.",
                )
            else:
                await self._activate(batch)
                batch.end_run(BatchStatus.COMPLETED)
        except DirectoryError as exc:
            self._fail_open_rows(batch, exc.message)
            batch.end_run(BatchStatus.FAILED, exc.message)
        except Exception:
            logger.exception("batch_crashed", extra={"batch_id": str(batch.id)})
            message = "The import stopped unexpectedly. Resume it to continue."
            self._fail_open_rows(batch, message)
            batch.end_run(BatchStatus.FAILED, message)
        logger.info(
            "batch_finished",
            extra={
                "batch_id": str(batch.id),
                "status": batch.status.value,
                "rows": len(batch.rows),
                "failed": batch.count(RowStatus.FAILED),
                "seconds": round(batch.elapsed_seconds, 2),
                "run": batch.runs,
            },
        )

    async def _create_missing(self, batch: Batch) -> None:
        if batch.runs > 1:
            batch.move_to(BatchStatus.VERIFYING)
            await self._reconcile(batch)

        for _ in range(self._settings.create_rounds):
            batch.move_to(BatchStatus.CREATING)
            pending = [row for row in batch.rows if row.status is RowStatus.PENDING]
            await asyncio.gather(*(self._create(batch, row) for row in pending))
            batch.move_to(BatchStatus.VERIFYING)
            if batch.count(RowStatus.UNCONFIRMED):
                await asyncio.sleep(self._settings.reconcile_settle_seconds)
            await self._reconcile(batch)
            if not batch.count(RowStatus.PENDING):
                return
        self._fail_open_rows(batch, "The directory never confirmed this hospital.")

    async def _create(self, batch: Batch, row: HospitalRow) -> None:
        row.mark(RowStatus.CREATING)
        batch.touch()
        try:
            record = await self._directory.create(batch.id, row.name, row.address, row.phone)
        except DirectoryError as exc:
            if exc.failure is Failure.UNCONFIRMED:
                row.mark(RowStatus.UNCONFIRMED)
            else:
                row.mark(RowStatus.FAILED, error=exc.message)
        else:
            row.mark(RowStatus.CREATED, hospital_id=record["id"])
        batch.touch()

    async def _reconcile(self, batch: Batch) -> None:
        records = {record["id"]: record for record in await self._directory.list_batch(batch.id)}
        for row in batch.rows:
            if row.hospital_id is not None and records.pop(row.hospital_id, None) is None:
                row.mark(RowStatus.PENDING)

        unclaimed: dict[tuple[Any, ...], list[int]] = defaultdict(list)
        for record in records.values():
            unclaimed[(record["name"], record["address"], record.get("phone"))].append(record["id"])
        for row in batch.rows:
            if row.status not in (RowStatus.PENDING, RowStatus.UNCONFIRMED):
                continue
            matches = unclaimed[row.identity]
            if matches:
                row.mark(RowStatus.CREATED, hospital_id=matches.pop(0))
            else:
                row.mark(RowStatus.PENDING)
        batch.touch()

        surplus = [hospital_id for ids in unclaimed.values() for hospital_id in ids]
        if surplus:
            logger.warning(
                "removing_duplicate_records",
                extra={"batch_id": str(batch.id), "count": len(surplus)},
            )
            await asyncio.gather(*(self._directory.delete_hospital(item) for item in surplus))

    async def _activate(self, batch: Batch) -> None:
        batch.move_to(BatchStatus.ACTIVATING)
        try:
            await self._directory.activate_batch(batch.id)
        except DirectoryError as exc:
            records = await self._directory.list_batch(batch.id)
            if len(records) != len(batch.rows) or not all(r.get("active") for r in records):
                raise DirectoryError(
                    exc.failure, "Every hospital was created, but activating the batch failed."
                ) from exc
        for row in batch.rows:
            row.mark(RowStatus.ACTIVATED, hospital_id=row.hospital_id)

    @staticmethod
    def _fail_open_rows(batch: Batch, message: str) -> None:
        for row in batch.rows:
            if row.status not in (RowStatus.CREATED, RowStatus.ACTIVATED, RowStatus.FAILED):
                row.mark(RowStatus.FAILED, error=message)
