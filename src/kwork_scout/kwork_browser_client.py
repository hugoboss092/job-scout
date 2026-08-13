from collections.abc import Callable
from dataclasses import dataclass
import re
from typing import Any, Protocol

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

from kwork_scout.models import ProjectCandidate


@dataclass(frozen=True)
class KworkBrowserPage:
    items: list[dict[str, Any]]


class KworkBrowserSession(Protocol):
    def load(self, url: str) -> KworkBrowserPage: ...

    def close(self) -> None: ...


def _clean_text(value: str | None) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def _first_text(card: Any, selector: str) -> str:
    locator = card.locator(selector)
    return _clean_text(locator.first.inner_text()) if locator.count() else ""


def _extract_customer_info(card_text: str) -> str:
    details: list[str] = []
    for pattern in (
        r"Покупатель:\s*[^\n]+",
        r"Размещено проектов на бирже:\s*\d+",
        r"Нанято:\s*\d+%",
    ):
        match = re.search(pattern, card_text)
        if match:
            details.append(_clean_text(match.group(0)))
    return " · ".join(details)


class PlaywrightKworkSession:
    def __init__(self, user_agent: str, browser_channel: str = "chrome") -> None:
        self._playwright = sync_playwright().start()
        self._browser = self._playwright.chromium.launch(
            channel=browser_channel,
            headless=True,
        )
        self._page = self._browser.new_page(locale="ru-RU", user_agent=user_agent)

    def load(self, url: str) -> KworkBrowserPage:
        response = self._page.goto(
            url,
            wait_until="domcontentloaded",
            timeout=45_000,
        )
        if response is not None and response.status >= 400:
            raise RuntimeError(f"Kwork returned HTTP {response.status}")
        try:
            self._page.wait_for_selector(".want-card", timeout=25_000)
        except PlaywrightTimeoutError as error:
            body = self._page.locator("body").inner_text().casefold()
            if "captcha" in body or "капч" in body or "подтвердите, что вы не робот" in body:
                raise RuntimeError("Kwork requested a CAPTCHA") from error
            if "проекты не найдены" in body:
                return KworkBrowserPage(items=[])
            raise RuntimeError("Kwork project list did not load") from error

        items: list[dict[str, Any]] = []
        cards = self._page.locator(".want-card")
        for index in range(cards.count()):
            card = cards.nth(index)
            title_link = card.locator(
                '.wants-card__header-title a[href^="/projects/"]'
            ).first
            if not title_link.count():
                continue
            description_nodes = card.locator(
                ".wants-card__description-text .breakwords.first-letter"
            )
            description = ""
            if description_nodes.count():
                description = _clean_text(description_nodes.last.inner_text())
            body = card.inner_text()
            deadline_match = re.search(r"Осталось:\s*[^\n]+", body)
            items.append(
                {
                    "url": title_link.get_attribute("href") or "",
                    "title": _clean_text(title_link.inner_text()),
                    "description": description,
                    "budget": _first_text(card, ".wants-card__right"),
                    "customer_info": _extract_customer_info(body),
                    "deadline": _clean_text(deadline_match.group(0))
                    if deadline_match
                    else "",
                }
            )
        return KworkBrowserPage(items=items)

    def close(self) -> None:
        self._browser.close()
        self._playwright.stop()


class KworkBrowserClient:
    def __init__(
        self,
        user_agent: str,
        max_pages: int = 3,
        browser_channel: str = "chrome",
        session_factory: Callable[[], KworkBrowserSession] | None = None,
    ) -> None:
        self.user_agent = user_agent
        self.max_pages = max(1, max_pages)
        self.browser_channel = browser_channel
        self.session_factory = session_factory

    def search(self) -> list[ProjectCandidate]:
        session = (
            self.session_factory()
            if self.session_factory is not None
            else PlaywrightKworkSession(self.user_agent, self.browser_channel)
        )
        projects: list[ProjectCandidate] = []
        seen_ids: set[str] = set()
        try:
            for page_number in range(1, self.max_pages + 1):
                page = session.load(self._build_url(page_number))
                if not page.items:
                    break
                for item in page.items:
                    project = self._map_item(item)
                    if project.source_id in seen_ids:
                        continue
                    seen_ids.add(project.source_id)
                    projects.append(project)
        finally:
            session.close()
        return projects

    @staticmethod
    def _build_url(page_number: int) -> str:
        if page_number <= 1:
            return "https://kwork.ru/projects?c=11"
        return f"https://kwork.ru/projects?c=11&page={page_number}"

    @staticmethod
    def _map_item(item: dict[str, Any]) -> ProjectCandidate:
        raw_url = str(item.get("url") or "")
        identifier = re.search(r"/projects/(\d+)", raw_url)
        if identifier is None:
            raise ValueError("Kwork project URL has no numeric id")
        url = raw_url if raw_url.startswith("http") else f"https://kwork.ru{raw_url}"
        return ProjectCandidate(
            source_id=identifier.group(1),
            title=_clean_text(str(item.get("title") or "Без названия")),
            description=_clean_text(str(item.get("description") or "")),
            budget=_clean_text(str(item.get("budget") or "")) or None,
            deadline=_clean_text(str(item.get("deadline") or "")) or None,
            customer_info=_clean_text(str(item.get("customer_info") or "")) or None,
            url=url,
        )
