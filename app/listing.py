import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID


@dataclass(frozen=True)
class HospitalFilter:
    query: str = ""
    active: bool | None = None
    batch_id: UUID | None = None

    def matches(self, hospital: dict[str, Any]) -> bool:
        if self.active is not None and hospital.get("active") is not self.active:
            return False
        if self.batch_id and hospital.get("creation_batch_id") != str(self.batch_id):
            return False
        needle = self.query.strip().casefold()
        return not needle or any(
            needle in str(hospital.get(field) or "").casefold()
            for field in ("name", "address", "phone", "id")
        )


@dataclass(frozen=True)
class Page:
    items: list[dict[str, Any]]
    page: int
    page_size: int
    total: int

    @property
    def pages(self) -> int:
        return math.ceil(self.total / self.page_size)


def find_hospitals(
    hospitals: Sequence[dict[str, Any]], criteria: HospitalFilter, page: int, page_size: int
) -> Page:
    matches = [hospital for hospital in hospitals if criteria.matches(hospital)]
    matches.sort(key=lambda hospital: hospital["id"], reverse=True)
    start = (page - 1) * page_size
    return Page(matches[start : start + page_size], page, page_size, len(matches))
