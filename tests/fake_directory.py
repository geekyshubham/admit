import asyncio
import json
import re
from collections import defaultdict
from typing import Any

import httpx

LOST_REPLY = "lost_reply"
LATE_DUPLICATE = "late_duplicate"
Fault = int | str | type[httpx.TransportError]


class FakeDirectory(httpx.AsyncBaseTransport):
    """Copies the behaviour of the deployed Hospital Directory API, with injectable faults."""

    def __init__(self, latency: float = 0) -> None:
        self.latency = latency
        self.hospitals: dict[int, dict[str, Any]] = {}
        self.calls: dict[str, int] = defaultdict(int)
        self.rejected_names: set[str] = set()
        self.max_in_flight = 0
        self._in_flight = 0
        self._next_id = 1
        self._faults: dict[str, list[Fault]] = defaultdict(list)

    def fail_next(self, method: str, *faults: Fault) -> None:
        self._faults[method].extend(faults)

    def in_batch(self, batch_id: str) -> list[dict[str, Any]]:
        return [h for h in self.hospitals.values() if h["creation_batch_id"] == batch_id]

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.calls[request.method] += 1
        self._in_flight += 1
        self.max_in_flight = max(self.max_in_flight, self._in_flight)
        try:
            if request.method == "POST":
                await asyncio.sleep(self.latency)
            faults = self._faults[request.method]
            fault = faults.pop(0) if faults else None
            if isinstance(fault, int):
                return httpx.Response(fault, json={"detail": "injected"}, request=request)
            if isinstance(fault, type):
                raise fault("injected", request=request)
            response = self._apply(request)
            if fault == LATE_DUPLICATE:
                self._apply(request)
            if fault == LOST_REPLY:
                raise httpx.ReadTimeout("injected", request=request)
            return response
        finally:
            self._in_flight -= 1

    def _apply(self, request: httpx.Request) -> httpx.Response:
        method, path = request.method, request.url.path
        if path == "/":
            return httpx.Response(200, json={"status": "OK"})
        if path == "/hospitals/" and method == "GET":
            return httpx.Response(200, json=list(self.hospitals.values()))
        if path == "/hospitals/" and method == "POST":
            return self._create(json.loads(request.content))
        if match := re.fullmatch(r"/hospitals/(\d+)", path):
            found = self.hospitals.pop(int(match[1]), None)
            return httpx.Response(204 if found else 404)
        if match := re.fullmatch(r"/hospitals/batch/([\w-]+)(/activate)?", path):
            return self._batch(method, match[1])
        return httpx.Response(404)

    def _create(self, body: dict[str, Any]) -> httpx.Response:
        if body["name"] in self.rejected_names:
            return httpx.Response(422, json={"detail": "rejected"})
        record = {"id": self._next_id, **body, "active": body.get("creation_batch_id") is None}
        self.hospitals[self._next_id] = record
        self._next_id += 1
        return httpx.Response(200, json=record)

    def _batch(self, method: str, batch_id: str) -> httpx.Response:
        records = self.in_batch(batch_id)
        if not records:
            return httpx.Response(404, json={"detail": "No hospitals found"})
        if method == "GET":
            return httpx.Response(200, json=records)
        if method == "DELETE":
            for record in records:
                del self.hospitals[record["id"]]
            return httpx.Response(200, json={"deleted_count": len(records)})
        if any(record["active"] for record in records):
            return httpx.Response(400, json={"detail": "already active"})
        for record in records:
            record["active"] = True
        return httpx.Response(200, json={"activated_count": len(records)})
