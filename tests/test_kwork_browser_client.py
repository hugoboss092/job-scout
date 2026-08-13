from kwork_scout.kwork_browser_client import (
    KworkBrowserClient,
    KworkBrowserPage,
    _extract_customer_info,
)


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


def test_browser_search_reads_kwork_pages_and_maps_project_cards() -> None:
    session = FakeBrowserSession(
        [
            KworkBrowserPage(
                items=[
                    {
                        "url": "/projects/3225133",
                        "title": "Несколько правок WordPress",
                        "description": "Исправить форму и интеграцию API",
                        "budget": "Желаемый бюджет: до 5 000 ₽",
                        "customer_info": "Покупатель: client · Нанято: 80%",
                        "deadline": "Осталось: 1 д. 20 ч.",
                    }
                ]
            ),
            KworkBrowserPage(
                items=[
                    {
                        "url": "https://kwork.ru/projects/3225000",
                        "title": "Telegram-бот на Python",
                        "description": "Нужен бот с базой данных",
                        "budget": "Цена до: 10 000 ₽",
                        "customer_info": "Покупатель: rocket",
                        "deadline": "Осталось: 23 ч.",
                    }
                ]
            ),
        ]
    )
    client = KworkBrowserClient(
        user_agent="KworkScout/0.1",
        max_pages=2,
        session_factory=lambda: session,
    )

    projects = client.search()

    assert session.urls == [
        "https://kwork.ru/projects?c=11",
        "https://kwork.ru/projects?c=11&page=2",
    ]
    assert session.closed is True
    assert [project.source_id for project in projects] == ["3225133", "3225000"]
    assert projects[0].url == "https://kwork.ru/projects/3225133"
    assert projects[0].budget == "Желаемый бюджет: до 5 000 ₽"
    assert projects[0].deadline == "Осталось: 1 д. 20 ч."
    assert projects[0].customer_info == "Покупатель: client · Нанято: 80%"


def test_browser_search_deduplicates_projects_and_stops_on_empty_page() -> None:
    item = {
        "url": "/projects/7",
        "title": "Python API",
        "description": "Разработка API",
        "budget": "Цена 5 000 ₽",
        "customer_info": "Покупатель: user",
        "deadline": "Осталось: 1 д.",
    }
    session = FakeBrowserSession(
        [
            KworkBrowserPage(items=[item]),
            KworkBrowserPage(items=[item]),
            KworkBrowserPage(items=[]),
        ]
    )
    client = KworkBrowserClient(
        user_agent="KworkScout/0.1",
        max_pages=5,
        session_factory=lambda: session,
    )

    projects = client.search()

    assert [project.source_id for project in projects] == ["7"]
    assert len(session.urls) == 3


def test_browser_search_closes_session_when_kwork_page_fails() -> None:
    class BrokenSession(FakeBrowserSession):
        def load(self, url):
            raise RuntimeError("Kwork requested a CAPTCHA")

    session = BrokenSession([])
    client = KworkBrowserClient(
        user_agent="KworkScout/0.1",
        session_factory=lambda: session,
    )

    try:
        client.search()
    except RuntimeError as error:
        assert str(error) == "Kwork requested a CAPTCHA"
    else:
        raise AssertionError("Expected the browser error to be propagated")

    assert session.closed is True


def test_extracts_customer_details_from_kwork_card_text() -> None:
    card_text = (
        "Python API\n"
        "Покупатель: rocket_user\n"
        "Размещено проектов на бирже: 12\n"
        "Нанято: 80%\n"
        "Осталось: 1 д."
    )

    assert _extract_customer_info(card_text) == (
        "Покупатель: rocket_user · Размещено проектов на бирже: 12 · Нанято: 80%"
    )
