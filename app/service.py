import asyncio
import hashlib
import logging
from uuid import UUID

from app.batches import Batch, BatchStatus, BatchStore
from app.config import Settings
from app.csv_parser import ParsedCsv, parse_csv
from app.directory import DirectoryClient, DirectoryError
from app.errors import ApiError
from app.processor import BatchProcessor

logger = logging.getLogger(__name__)


class BulkImportService:
    def __init__(self, settings: Settings, directory: DirectoryClient) -> None:
        self._settings = settings
        self._directory = directory
        self._store = BatchStore(settings.batch_ttl_seconds, settings.max_stored_batches)
        self._processor = BatchProcessor(directory, settings)
        self._tasks: dict[UUID, asyncio.Task[None]] = {}

    def validate(self, content: bytes) -> ParsedCsv:
        return parse_csv(content, self._settings.max_rows)

    def submit(
        self, content: bytes, filename: str | None, idempotency_key: str | None, client: str
    ) -> Batch:
        fingerprint = hashlib.sha256(content).hexdigest()
        if idempotency_key and (previous := self._store.find_submission(idempotency_key)):
            if previous[0] != fingerprint:
                raise ApiError(
                    422, "idempotency_mismatch", "This Idempotency-Key was used for another file."
                )
            return previous[1]

        parsed = self.validate(content)
        if not parsed.valid:
            raise ApiError(
                422,
                "invalid_csv",
                "Nothing was imported because the file has problems to fix.",
                details=[vars(issue) for issue in parsed.errors],
            )
        self._require_capacity(client)
        batch = Batch.from_csv(parsed.rows, filename, client)
        self._store.add(batch, (idempotency_key, fingerprint) if idempotency_key else None)
        self._start(batch)
        return batch

    def get(self, batch_id: UUID) -> Batch:
        batch = self._store.get(batch_id)
        if batch is None:
            raise ApiError(404, "batch_not_found", "This batch doesn't exist or has expired.")
        return batch

    def resume(self, batch_id: UUID, client: str) -> Batch:
        batch = self.get(batch_id)
        if not batch.resumable:
            raise ApiError(
                409,
                "not_resumable",
                f"Only failed batches can be resumed. This one is {_label(batch)}.",
            )
        self._require_capacity(client)
        batch.owner = client
        self._start(batch)
        return batch

    async def discard(self, batch_id: UUID) -> Batch:
        batch = self.get(batch_id)
        if not batch.resumable:
            raise ApiError(
                409,
                "not_discardable",
                f"Only failed batches can be discarded. This one is {_label(batch)}.",
            )
        message = batch.message
        batch.move_to(BatchStatus.DISCARDING)
        try:
            await self._directory.delete_batch(batch.id)
        except DirectoryError as exc:
            batch.message = message
            batch.move_to(BatchStatus.FAILED)
            raise ApiError(502, "directory_unavailable", exc.message) from exc
        except BaseException:
            batch.message = message
            batch.move_to(BatchStatus.FAILED)
            raise
        batch.message = "The batch was discarded and its hospitals were removed."
        batch.move_to(BatchStatus.DISCARDED)
        return batch

    async def wait(self, batch: Batch) -> None:
        task = self._tasks.get(batch.id)
        if task:
            await asyncio.wait({task}, timeout=self._settings.sync_wait_seconds)

    async def shutdown(self) -> None:
        tasks = list(self._tasks.values())
        if not tasks:
            return
        _, unfinished = await asyncio.wait(tasks, timeout=self._settings.shutdown_grace_seconds)
        for task in unfinished:
            task.cancel()
        await asyncio.gather(*unfinished, return_exceptions=True)

    def _require_capacity(self, client: str) -> None:
        active = self._store.active()
        allowance = self._settings.max_active_batches_per_client
        if sum(batch.owner == client for batch in active) >= allowance:
            raise ApiError(
                429,
                "too_many_running",
                f"You already have {allowance} imports running. Wait for one to finish.",
                headers={"Retry-After": "5"},
            )
        if len(active) >= self._settings.max_active_batches:
            raise ApiError(
                503,
                "at_capacity",
                "Too many imports are running. Try again in a few seconds.",
                headers={"Retry-After": "10"},
            )

    def _start(self, batch: Batch) -> None:
        batch.begin_run()
        task = asyncio.create_task(self._processor.run(batch), name=f"batch-{batch.id}")
        self._tasks[batch.id] = task
        task.add_done_callback(lambda finished: self._forget(batch.id, finished))
        logger.info(
            "batch_started",
            extra={"batch_id": str(batch.id), "rows": len(batch.rows), "run": batch.runs},
        )

    def _forget(self, batch_id: UUID, task: asyncio.Task[None]) -> None:
        if self._tasks.get(batch_id) is task:
            del self._tasks[batch_id]


def _label(batch: Batch) -> str:
    return batch.status.value if batch.settled else "still running"
