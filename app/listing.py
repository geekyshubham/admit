import math
from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from app.schemas import Hospital


@dataclass(frozen=True)
class HospitalFilter:
    query: str = ""
    active: bool | None = None
    batch_id: UUID | None = None

    def matches(self, hospital: Hospital) -> bool:
        if self.active is not None and hospital.active is not self.active:
            return False
        if self.batch_id and hospital.creation_batch_id != self.batch_id:
            return False
        needle = self.query.strip().casefold()
        return not needle or any(
            needle in value.casefold()
            for value in (hospital.name, hospital.address, hospital.phone or "", str(hospital.id))
        )


@dataclass(frozen=True)
class Page:
    items: list[Hospital]
    page: int
    page_size: int
    total: int

    @property
    def pages(self) -> int:
        return math.ceil(self.total / self.page_size)


def find_hospitals(
    hospitals: Sequence[Hospital], criteria: HospitalFilter, page: int, page_size: int
) -> Page:
    matches = [hospital for hospital in hospitals if criteria.matches(hospital)]
    start = (page - 1) * page_size
    return Page(matches[start : start + page_size], page, page_size, len(matches))
