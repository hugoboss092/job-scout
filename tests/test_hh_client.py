from kwork_scout.hh_client import HHClient
from kwork_scout.hh_models import HHSearchFilters


class FakeResponse:
    def raise_for_status(self) -> None:
        pass

    def json(self):
        return {
            "found": 1,
            "items": [
                {
                    "id": "123",
                    "name": "Python-разработчик",
                    "alternate_url": "https://hh.ru/vacancy/123",
                    "employer": {"name": "Ракета"},
                    "area": {"name": "Москва"},
                    "salary": {"from": 180000, "to": 240000, "currency": "RUR", "gross": False},
                    "schedule": {"id": "remote", "name": "Удаленная работа"},
                    "experience": {"id": "between1And3", "name": "От 1 года до 3 лет"},
                    "snippet": {"requirement": "Python, FastAPI", "responsibility": "Разработка API"},
                    "published_at": "2026-07-26T10:00:00+0300",
                }
            ],
        }


class FakeHttpClient:
    def __init__(self) -> None:
        self.url = None
        self.params = None
        self.headers = None

    def get(self, url, params, headers):
        self.url = url
        self.params = params
        self.headers = headers
        return FakeResponse()


def test_searches_official_hh_api_and_maps_vacancy() -> None:
    http = FakeHttpClient()
    filters = HHSearchFilters(
        text="Python разработчик",
        area="113",
        schedule="remote",
        salary=150000,
    )

    result = HHClient("HHScout/0.1 (owner@example.com)", client=http).search(filters)

    assert http.url == "https://api.hh.ru/vacancies"
    assert http.params["text"] == "Python разработчик"
    assert http.params["area"] == "113"
    assert http.params["schedule"] == "remote"
    assert http.params["salary"] == 150000
    assert http.headers["HH-User-Agent"] == "HHScout/0.1 (owner@example.com)"
    assert result.found == 1
    assert result.vacancies[0].title == "Python-разработчик"
    assert result.vacancies[0].employer == "Ракета"
    assert result.vacancies[0].salary_from == 180000


def test_sends_access_token_when_hh_application_is_connected() -> None:
    http = FakeHttpClient()

    HHClient(
        "HHScout/0.1 (owner@example.com)",
        access_token="hh-access-token",
        client=http,
    ).search(HHSearchFilters())

    assert http.headers["Authorization"] == "Bearer hh-access-token"
