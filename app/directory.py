import asyncio
import logging
import random
import time
from enum import Enum
from typing import Any
from uuid import UUID

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)

NOT_APPLIED_STATUSES = {429, 503}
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
            ),
        )
        self._slots = asyncio.Semaphore(settings.directory_max_concurrency)
        self._wake_lock = asyncio.Lock()
        self._list_lock = asyncio.Lock()
        self._last_contact: float | None = None
        self._last_wake_failed = False
        self._list_cache: tuple[float, list[dict[str, Any]]] | None = None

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

    async def create(
        self, batch_id: UUID, name: str, address: str, phone: str | None
    ) -> dict[str, Any]:
        payload = {
            "name": name,
            "address": address,
            "phone": phone,
            "creation_batch_id": str(batch_id),
        }
        response = await self._request("POST", "/hospitals/", json=payload, repeatable=False)
        self._list_cache = None
        record = _json(response)
        if not isinstance(record, dict) or not isinstance(record.get("id"), int):
            raise DirectoryError(
                Failure.UNCONFIRMED, "The directory's reply didn't include a hospital ID."
            )
        return record

    async def list_batch(self, batch_id: UUID) -> list[dict[str, Any]]:
        try:
            response = await self._request("GET", f"/hospitals/batch/{batch_id}")
        except DirectoryError as exc:
            if exc.status == 404:
                return []
            raise
        return _json_list(response)

    async def list_all(self) -> list[dict[str, Any]]:
        async with self._list_lock:
            now = time.monotonic()
            if self._list_cache and now - self._list_cache[0] < (
                self._settings.directory_cache_seconds
            ):
                return self._list_cache[1]
            hospitals = _json_list(await self._request("GET", "/hospitals/"))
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
        json: dict[str, Any] | None = None,
        repeatable: bool = True,
    ) -> httpx.Response:
        attempt = 0
        while True:
            attempt += 1
            retry_after: float | None = None
            try:
                async with self._slots:
                    response = await self._http.request(method, path, json=json)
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
                if response.is_success:
                    return response
                error = _error_from(response)
                retry_after = _retry_after(response)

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

    def _delay(self, attempt: int, retry_after: float | None) -> float:
        ceiling = self._settings.directory_backoff_max_seconds
        if retry_after is not None:
            return min(retry_after, ceiling)
        base = self._settings.directory_backoff_base_seconds * 2 ** (attempt - 1)
        return random.uniform(0.5, 1) * min(base, ceiling)


def _error_from(response: httpx.Response) -> DirectoryError:
    status = response.status_code
    if status in NOT_APPLIED_STATUSES:
        return DirectoryError(Failure.UNAVAILABLE, "The hospital directory is busy.", status)
    if status >= 500:
        return DirectoryError(
            Failure.UNCONFIRMED, f"The hospital directory failed ({status}).", status
        )
    return DirectoryError(
        Failure.REJECTED, f"The directory rejected this request ({status}).", status
    )


def _retry_after(response: httpx.Response) -> float | None:
    value = response.headers.get("retry-after", "")
    return float(value) if value.isdigit() else None


def _json(response: httpx.Response) -> Any:
    try:
        return response.json()
    except ValueError as exc:
        raise DirectoryError(
            Failure.UNCONFIRMED, "The directory sent a reply we couldn't read."
        ) from exc


def _json_list(response: httpx.Response) -> list[dict[str, Any]]:
    data = _json(response)
    if not isinstance(data, list):
        raise DirectoryError(Failure.UNCONFIRMED, "The directory sent a reply we couldn't read.")
    return data
