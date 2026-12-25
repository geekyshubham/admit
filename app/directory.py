import asyncio
import json
import logging
import random
import time
from dataclasses import dataclass
from enum import Enum
from typing import Any
from uuid import UUID

import httpx
from pydantic import TypeAdapter, ValidationError

from app.config import Settings
from app.schemas import Hospital

logger = logging.getLogger(__name__)

NOT_APPLIED_STATUSES = {429, 503}
UNREADABLE = "The directory sent a reply we couldn't read."
HOSPITALS = TypeAdapter(list[Hospital])
NOT_SENT_ERRORS = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout)


class Failure(str, Enum):
    REJECTED = "rejected"
    UNAVAILABLE = "unavailable"
    UNCONFIRMED = "unconfirmed"


class DirectoryError(Exception):
    def __init__(self, failure: Failure, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.failure = failure
        self.message = message
        self.status = status


@dataclass(frozen=True)
class Reply:
    status: int
    retry_after: float | None
    body: bytes

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300


class DirectoryClient:
    """Resilient client for the Hospital Directory API."""

    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None):
        self._settings = settings
        self._http = httpx.AsyncClient(
            base_url=settings.directory_base_url,
            transport=transport,
            timeout=httpx.Timeout(
                settings.directory_timeout_seconds,
                connect=settings.directory_connect_timeout_seconds,
                pool=None,
            ),
            limits=httpx.Limits(
                max_connections=settings.directory_max_concurrency + 5,
                max_keepalive_connections=settings.directory_max_concurrency,
                keepalive_expiry=60,
            ),
        )
        self._slots = asyncio.Semaphore(settings.directory_max_concurrency)
        self._wake_lock = asyncio.Lock()
        self._list_lock = asyncio.Lock()
        self._last_contact: float | None = None
        self._last_wake_failed = False
        self._list_cache: tuple[float, list[Hospital]] | None = None

    async def close(self) -> None:
        await self._http.aclose()

    @property
    def awake(self) -> bool:
        return (
            self._last_contact is not None
            and time.monotonic() - self._last_contact < self._settings.directory_awake_for_seconds
        )

    @property
    def waking(self) -> bool:
        return self._wake_lock.locked()

    @property
    def last_wake_failed(self) -> bool:
        return self._last_wake_failed

    async def wake(self) -> None:
        async with self._wake_lock:
            if self.awake:
                return
            deadline = time.monotonic() + self._settings.directory_wake_timeout_seconds
            delay = self._settings.directory_backoff_base_seconds
            while (remaining := deadline - time.monotonic()) > 0:
                try:
                    response = await self._http.get("/", timeout=remaining)
                    if response.is_success:
                        self._last_contact = time.monotonic()
                        self._last_wake_failed = False
                        return
                except httpx.HTTPError as exc:
                    logger.warning("directory_wake_retry", extra={"reason": type(exc).__name__})
                await asyncio.sleep(min(delay, max(deadline - time.monotonic(), 0)))
                delay = min(delay * 2, self._settings.directory_backoff_max_seconds)
            self._last_wake_failed = True
            raise DirectoryError(
                Failure.UNAVAILABLE, "The hospital directory isn't responding. Try again shortly."
            )

    async def create(self, batch_id: UUID, name: str, address: str, phone: str | None) -> int:
        payload = {
            "name": name,
            "address": address,
            "phone": phone,
            "creation_batch_id": str(batch_id),
        }
        reply = await self._request("POST", "/hospitals/", payload=payload, repeatable=False)
        self._list_cache = None
        record = _parse(reply)
        if not isinstance(record, dict) or not isinstance(record.get("id"), int):
            raise DirectoryError(
                Failure.UNCONFIRMED, "The directory's reply didn't include a hospital ID."
            )
        return int(record["id"])

    async def list_batch(self, batch_id: UUID) -> list[Hospital]:
        try:
            reply = await self._request("GET", f"/hospitals/batch/{batch_id}")
        except DirectoryError as exc:
            if exc.status == 404:
                return []
            raise
        try:
            return HOSPITALS.validate_python(_parse(reply))
        except ValidationError as exc:
            raise DirectoryError(Failure.UNCONFIRMED, UNREADABLE) from exc

    async def list_all(self) -> list[Hospital]:
        async with self._list_lock:
            now = time.monotonic()
            if self._list_cache and now - self._list_cache[0] < (
                self._settings.directory_cache_seconds
            ):
                return self._list_cache[1]
            hospitals = _readable_hospitals(_parse(await self._request("GET", "/hospitals/")))
            self._list_cache = (time.monotonic(), hospitals)
            return hospitals

    async def activate_batch(self, batch_id: UUID) -> None:
        await self._request("PATCH", f"/hospitals/batch/{batch_id}/activate")
        self._list_cache = None

    async def delete_batch(self, batch_id: UUID) -> None:
        await self._delete(f"/hospitals/batch/{batch_id}")

    async def delete_hospital(self, hospital_id: int) -> None:
        await self._delete(f"/hospitals/{hospital_id}")

    async def _delete(self, path: str) -> None:
        try:
            await self._request("DELETE", path)
        except DirectoryError as exc:
            if exc.status != 404:
                raise
        self._list_cache = None

    async def _request(
        self,
        method: str,
        path: str,
        *,
        payload: dict[str, Any] | None = None,
        repeatable: bool = True,
    ) -> Reply:
        attempt = 0
        while True:
            attempt += 1
            retry_after: float | None = None
            try:
                async with self._slots:
                    reply = await self._send(method, path, payload)
            except NOT_SENT_ERRORS:
                error = DirectoryError(
                    Failure.UNAVAILABLE, "Couldn't reach the hospital directory."
                )
            except httpx.TransportError:
                error = DirectoryError(
                    Failure.UNCONFIRMED, "The directory didn't reply, so this isn't confirmed."
                )
            else:
                self._last_contact = time.monotonic()
                if reply.ok:
                    return reply
                error = _error_from(reply.status)
                retry_after = reply.retry_after

            can_repeat = error.failure is Failure.UNAVAILABLE or (
                error.failure is Failure.UNCONFIRMED and repeatable
            )
            if not can_repeat or attempt >= self._settings.directory_max_attempts:
                raise error
            delay = self._delay(attempt, retry_after)
            logger.warning(
                "directory_retry",
                extra={"method": method, "attempt": attempt, "delay_seconds": round(delay, 2)},
            )
            await asyncio.sleep(delay)

    async def _send(self, method: str, path: str, payload: dict[str, Any] | None) -> Reply:
        limit = self._settings.directory_max_response_bytes
        async with self._http.stream(method, path, json=payload) as response:
            body = bytearray()
            async for chunk in response.aiter_bytes():
                body += chunk
                if len(body) > limit:
                    raise DirectoryError(
                        Failure.REJECTED, "The directory's reply is too large to read."
                    )
            header = response.headers.get("retry-after", "")
            retry_after = float(header) if header.isascii() and header.isdigit() else None
            return Reply(response.status_code, retry_after, bytes(body))

    def _delay(self, attempt: int, retry_after: float | None) -> float:
        ceiling = self._settings.directory_backoff_max_seconds
        if retry_after is not None:
            return min(retry_after, ceiling)
        base = self._settings.directory_backoff_base_seconds * 2 ** (attempt - 1)
        return random.uniform(0.5, 1) * min(base, ceiling)


def _error_from(status: int) -> DirectoryError:
    if status in NOT_APPLIED_STATUSES:
        return DirectoryError(Failure.UNAVAILABLE, "The hospital directory is busy.", status)
    if status >= 500:
        return DirectoryError(
            Failure.UNCONFIRMED, f"The hospital directory failed ({status}).", status
        )
    return DirectoryError(
        Failure.REJECTED, f"The directory rejected this request ({status}).", status
    )


def _parse(reply: Reply) -> Any:
    try:
        return json.loads(reply.body)
    except ValueError as exc:
        raise DirectoryError(Failure.UNCONFIRMED, UNREADABLE) from exc


def _readable_hospitals(records: Any) -> list[Hospital]:
    if not isinstance(records, list):
        raise DirectoryError(Failure.UNCONFIRMED, UNREADABLE)
    hospitals = []
    for record in records:
        try:
            hospitals.append(Hospital.model_validate(record))
        except ValidationError:
            continue
    skipped = len(records) - len(hospitals)
    if skipped:
        logger.warning("skipped_unreadable_hospitals", extra={"count": skipped})
    return sorted(hospitals, key=lambda hospital: hospital.id, reverse=True)
