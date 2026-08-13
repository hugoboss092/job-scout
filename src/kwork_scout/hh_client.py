from dataclasses import dataclass
import re
from typing import Any

import httpx

from kwork_scout.hh_models import HHSearchFilters, HHVacancy


@dataclass(frozen=True)
class HHSearchResult:
    found: int
    vacancies: list[HHVacancy]


def _plain(value: str | None) -> str:
    return re.sub(r"<[^>]+>", "", value or "")


class HHClient:
    def __init__(
        self,
        user_agent: str,
        access_token: str | None = None,
        client: Any | None = None,
    ) -> None:
        self.user_agent = user_agent
        self.access_token = access_token
        self.client = client or httpx.Client(timeout=25)

    def search(self, filters: HHSearchFilters) -> HHSearchResult:
        params = {
            key: value
            for key, value in filters.model_dump().items()
            if value not in {None, ""}
        }
        headers = {"HH-User-Agent": self.user_agent}
        if self.access_token:
            headers["Authorization"] = f"Bearer {self.access_token}"
        response = self.client.get(
            "https://api.hh.ru/vacancies",
            params=params,
            headers=headers,
        )
        response.raise_for_status()
        payload = response.json()
        vacancies = [self._map_vacancy(item) for item in payload.get("items", [])]
        return HHSearchResult(found=int(payload.get("found", 0)), vacancies=vacancies)

    @staticmethod
    def _map_vacancy(item: dict[str, Any]) -> HHVacancy:
        salary = item.get("salary") or {}
        return HHVacancy(
            id=str(item["id"]),
            title=str(item.get("name") or "Без названия"),
            employer=str((item.get("employer") or {}).get("name") or "Компания не указана"),
            area=str((item.get("area") or {}).get("name") or "Регион не указан"),
            url=str(item.get("alternate_url") or "https://hh.ru"),
            salary_from=salary.get("from"),
            salary_to=salary.get("to"),
            currency=salary.get("currency"),
            salary_gross=salary.get("gross"),
            schedule=(item.get("schedule") or {}).get("name"),
            experience=(item.get("experience") or {}).get("name"),
            requirement=_plain((item.get("snippet") or {}).get("requirement")),
            responsibility=_plain((item.get("snippet") or {}).get("responsibility")),
            published_at=item.get("published_at"),
        )
