from collections.abc import Callable
from dataclasses import dataclass
import re
from typing import Any, Protocol
from urllib.parse import urlencode

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

from kwork_scout.hh_client import HHSearchResult
from kwork_scout.hh_models import HHSearchFilters, HHVacancy


@dataclass(frozen=True)
class HHBrowserPage:
    found: int
    items: list[dict[str, Any]]


class HHBrowserSession(Protocol):
    def load(self, url: str) -> HHBrowserPage: ...

    def close(self) -> None: ...


def _clean_text(value: str | None) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def _card_text(card: Any, selector: str) -> str:
    locator = card.locator(selector)
    return _clean_text(locator.first.inner_text()) if locator.count() else ""


class PlaywrightHHSession:
    def __init__(self, user_agent: str, browser_channel: str = "chrome") -> None:
        self._playwright = sync_playwright().start()
        self._browser = self._playwright.chromium.launch(
            channel=browser_channel,
            headless=True,
        )
        self._page = self._browser.new_page(locale="ru-RU", user_agent=user_agent)

    def load(self, url: str) -> HHBrowserPage:
        response = self._page.goto(
            url,
            wait_until="domcontentloaded",
            timeout=45_000,
        )
        if response is not None and response.status >= 400:
            raise RuntimeError(f"HH.ru returned HTTP {response.status}")
        try:
            self._page.wait_for_selector(
                '[data-qa="vacancy-serp__vacancy"]',
                timeout=25_000,
            )
        except PlaywrightTimeoutError as error:
            body = self._page.locator("body").inner_text().casefold()
            if "captcha" in body or "робот" in body or "подтвердите" in body:
                raise RuntimeError("HH.ru requested a CAPTCHA") from error
            if "ничего не найдено" in body:
                return HHBrowserPage(found=0, items=[])
            raise RuntimeError("HH.ru vacancy list did not load") from error

        heading = _card_text(self._page, "h1")
        found_match = re.search(r"([\d\s]+)", heading)
        found = int(re.sub(r"\D", "", found_match.group(1))) if found_match else 0
        items: list[dict[str, Any]] = []
        cards = self._page.locator('[data-qa="vacancy-serp__vacancy"]')
        for index in range(cards.count()):
            card = cards.nth(index)
            title_link = card.locator('[data-qa="serp-item__title"]').first
            url_value = title_link.get_attribute("href") or ""
            if not re.search(r"/vacancy/\d+", url_value):
                continue
            items.append(
                {
                    "url": url_value,
                    "title": _clean_text(title_link.inner_text()),
                    "employer": _card_text(
                        card, '[data-qa="vacancy-serp__vacancy-employer-text"]'
                    ),
                    "area": _card_text(
                        card, '[data-qa="vacancy-serp__vacancy-address"]'
                    ),
                    "salary": _card_text(
                        card, '[data-qa="vacancy-serp__compensation"]'
                    ),
                    "experience": _card_text(
                        card,
                        '[data-qa^="vacancy-serp__vacancy-work-experience-"]',
                    ),
                    "remote": card.locator(
                        '[data-qa="vacancy-label-work-schedule-remote"]'
                    ).count()
                    > 0,
                    "responsibility": _card_text(
                        card,
                        '[data-qa="vacancy-serp__vacancy_snippet_responsibility"]',
                    ),
                    "requirement": _card_text(
                        card,
                        '[data-qa="vacancy-serp__vacancy_snippet_requirement"]',
                    ),
                }
            )
        return HHBrowserPage(found=found, items=items)

    def close(self) -> None:
        self._browser.close()
        self._playwright.stop()


class HHBrowserClient:
    def __init__(
        self,
        user_agent: str,
        max_pages: int = 3,
        browser_channel: str = "chrome",
        session_factory: Callable[[], HHBrowserSession] | None = None,
    ) -> None:
        self.user_agent = user_agent
        self.max_pages = max(1, max_pages)
        self.browser_channel = browser_channel
        self.session_factory = session_factory

    def search(self, filters: HHSearchFilters) -> HHSearchResult:
        session = (
            self.session_factory()
            if self.session_factory is not None
            else PlaywrightHHSession(self.user_agent, self.browser_channel)
        )
        vacancies: list[HHVacancy] = []
        seen_ids: set[str] = set()
        found = 0
        try:
            for page_number in range(self.max_pages):
                page = session.load(self._build_url(filters, page_number))
                if page_number == 0:
                    found = page.found
                for item in page.items:
                    vacancy = self._map_item(item)
                    if vacancy.id in seen_ids:
                        continue
                    seen_ids.add(vacancy.id)
                    vacancies.append(vacancy)
                if not page.items or (found and len(vacancies) >= found):
                    break
        finally:
            session.close()
        return HHSearchResult(found=found or len(vacancies), vacancies=vacancies)

    @staticmethod
    def _build_url(filters: HHSearchFilters, page_number: int) -> str:
        params: dict[str, Any] = {
            "text": filters.text,
            "items_on_page": filters.per_page,
            "page": page_number,
            "order_by": "publication_time",
            "enable_snippets": "true",
        }
        if filters.area:
            params["area"] = filters.area
        if filters.schedule:
            params["schedule"] = filters.schedule
        if filters.salary is not None:
            params["salary"] = filters.salary
        return "https://hh.ru/search/vacancy?" + urlencode(params)

    @staticmethod
    def _map_item(item: dict[str, Any]) -> HHVacancy:
        url = str(item.get("url") or "")
        identifier = re.search(r"/vacancy/(\d+)", url)
        if identifier is None:
            raise ValueError("HH.ru vacancy URL has no numeric id")
        salary_from, salary_to, currency, gross = _parse_salary(
            str(item.get("salary") or "")
        )
        return HHVacancy(
            id=identifier.group(1),
            title=_clean_text(str(item.get("title") or "Без названия")),
            employer=_clean_text(str(item.get("employer") or "Компания не указана")),
            area=_clean_text(str(item.get("area") or "Регион не указан")),
            url=url,
            salary_from=salary_from,
            salary_to=salary_to,
            currency=currency,
            salary_gross=gross,
            schedule="Можно удалённо" if item.get("remote") else None,
            experience=_clean_text(str(item.get("experience") or "")) or None,
            requirement=_clean_text(str(item.get("requirement") or "")),
            responsibility=_clean_text(str(item.get("responsibility") or "")),
        )


def _parse_salary(
    value: str,
) -> tuple[int | None, int | None, str | None, bool | None]:
    normalized = _clean_text(value).replace("\xa0", " ")
    numbers = [
        int(re.sub(r"\D", "", match))
        for match in re.findall(r"\d[\d\s]*", normalized)
    ]
    salary_from: int | None = None
    salary_to: int | None = None
    lowered = normalized.casefold()
    if len(numbers) >= 2:
        salary_from, salary_to = numbers[0], numbers[1]
    elif numbers:
        if lowered.startswith("до "):
            salary_to = numbers[0]
        elif lowered.startswith("от "):
            salary_from = numbers[0]
        else:
            salary_from = salary_to = numbers[0]
    currency = None
    for marker, code in (("₽", "RUR"), ("$", "USD"), ("€", "EUR"), ("₸", "KZT")):
        if marker in normalized:
            currency = code
            break
    gross = None
    if "на руки" in lowered:
        gross = False
    elif "до вычета" in lowered:
        gross = True
    return salary_from, salary_to, currency, gross
