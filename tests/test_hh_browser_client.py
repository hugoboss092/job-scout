from urllib.parse import parse_qs, urlparse

from kwork_scout.hh_browser_client import HHBrowserClient, HHBrowserPage
from kwork_scout.hh_models import HHSearchFilters


class FakeBrowserSession:
    def __init__(self, pages):
        self.pages = list(pages)
        self.urls = []
        self.closed = False

    def load(self, url):
        self.urls.append(url)
        return self.pages.pop(0)

    def close(self):
        self.closed = True


def test_browser_search_reads_multiple_hh_pages_and_maps_cards() -> None:
    session = FakeBrowserSession(
        [
            HHBrowserPage(
                found=2,
                items=[
                    {
                        "url": "https://hh.ru/vacancy/101?query=Python",
                        "title": "Python backend developer",
                        "employer": "Rocket",
                        "area": "Moscow",
                        "salary": "180 000 - 240 000 ₽ за месяц, на руки",
                        "experience": "Опыт 1-3 года",
                        "remote": True,
                        "responsibility": "Разработка REST API",
                        "requirement": "Python, FastAPI",
                    }
                ],
            ),
            HHBrowserPage(
                found=2,
                items=[
                    {
                        "url": "https://hh.ru/vacancy/102",
                        "title": "React developer",
                        "employer": "Web Studio",
                        "area": "Saint Petersburg",
                        "salary": "до 200 000 ₽ за месяц",
                        "experience": "Без опыта",
                        "remote": False,
                        "responsibility": "Разработка интерфейсов",
                        "requirement": "React, TypeScript",
                    }
                ],
            ),
        ]
    )
    client = HHBrowserClient(
        user_agent="HHScout/0.1",
        max_pages=3,
        session_factory=lambda: session,
    )

    result = client.search(
        HHSearchFilters(
            text="Python developer",
            area="113",
            schedule="remote",
            salary=150000,
            per_page=20,
        )
    )

    first_query = parse_qs(urlparse(session.urls[0]).query)
    assert first_query["text"] == ["Python developer"]
    assert first_query["area"] == ["113"]
    assert first_query["schedule"] == ["remote"]
    assert first_query["salary"] == ["150000"]
    assert first_query["enable_snippets"] == ["true"]
    assert first_query["order_by"] == ["publication_time"]
    assert first_query["page"] == ["0"]
    assert parse_qs(urlparse(session.urls[1]).query)["page"] == ["1"]
    assert session.closed is True
    assert result.found == 2
    assert [vacancy.id for vacancy in result.vacancies] == ["101", "102"]
    assert result.vacancies[0].salary_from == 180000
    assert result.vacancies[0].salary_to == 240000
    assert result.vacancies[0].currency == "RUR"
    assert result.vacancies[0].schedule == "Можно удалённо"
    assert result.vacancies[1].salary_from is None
    assert result.vacancies[1].salary_to == 200000


def test_browser_search_closes_session_when_hh_page_fails() -> None:
    class BrokenSession(FakeBrowserSession):
        def load(self, url):
            self.urls.append(url)
            raise RuntimeError("captcha")

    session = BrokenSession([])
    client = HHBrowserClient(
        user_agent="HHScout/0.1",
        session_factory=lambda: session,
    )

    try:
        client.search(HHSearchFilters(text="Python"))
    except RuntimeError as error:
        assert str(error) == "captcha"
    else:
        raise AssertionError("Expected the browser error to be propagated")

    assert session.closed is True
