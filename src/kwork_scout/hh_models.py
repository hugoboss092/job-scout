from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field


class HHSearchFilters(BaseModel):
    text: str = "Python разработчик"
    area: str | None = "113"
    schedule: str | None = "remote"
    salary: int | None = None
    per_page: int = Field(default=20, ge=1, le=100)


class HHVacancy(BaseModel):
    id: str
    title: str
    employer: str
    area: str
    url: str
    salary_from: int | None = None
    salary_to: int | None = None
    currency: str | None = None
    salary_gross: bool | None = None
    schedule: str | None = None
    experience: str | None = None
    requirement: str = ""
    responsibility: str = ""
    published_at: str | None = None


class HHStoredVacancy(HHVacancy):
    status: Literal["new", "applied", "rejected"] = "new"
    discovered_at: str | None = None
    decision_at: str | None = None
    notified: bool = False


@dataclass(frozen=True)
class HHStats:
    total: int
    new: int
    applied: int
    rejected: int


@dataclass
class HHScanStats:
    received: int = 0
    filtered: int = 0
    notified: int = 0
    duplicates: int = 0
    failed: int = 0
