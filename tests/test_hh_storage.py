from datetime import datetime

from kwork_scout.hh_models import HHVacancy
from kwork_scout.hh_storage import HHVacancyRepository


def sample_hh_vacancy(vacancy_id: str = "123") -> HHVacancy:
    return HHVacancy(
        id=vacancy_id,
        title="Python-разработчик",
        employer="Ракета",
        area="Москва",
        url=f"https://hh.ru/vacancy/{vacancy_id}",
        salary_from=180000,
        salary_to=240000,
        currency="RUR",
        schedule="Удаленная работа",
        experience="От 1 года до 3 лет",
        requirement="Python, FastAPI",
        responsibility="Разработка API",
        published_at="2026-07-26T10:00:00+0300",
    )


def test_hh_repository_deduplicates_and_tracks_decisions(tmp_path) -> None:
    repository = HHVacancyRepository(
        tmp_path / "scout.db",
        now_provider=lambda: datetime(2026, 7, 26, 12, 0),
    )
    repository.initialize()

    assert repository.add(sample_hh_vacancy()) is True
    assert repository.add(sample_hh_vacancy()) is False
    repository.set_status("123", "applied")

    saved = repository.get("123")
    assert saved is not None
    assert saved.status == "applied"
    assert repository.stats().total == 1
    assert repository.stats().applied == 1


def test_hh_repository_lists_newest_vacancies_by_status(tmp_path) -> None:
    repository = HHVacancyRepository(tmp_path / "scout.db")
    repository.initialize()
    repository.add(sample_hh_vacancy("1"))
    repository.add(sample_hh_vacancy("2"))
    repository.set_status("1", "rejected")

    assert [item.id for item in repository.list(status="new")] == ["2"]
    assert [item.id for item in repository.list(status="rejected")] == ["1"]


def test_hh_repository_stores_exact_vacancies_in_each_new_batch(tmp_path) -> None:
    repository = HHVacancyRepository(tmp_path / "scout.db")
    repository.initialize()
    repository.add(sample_hh_vacancy("1"))
    repository.add(sample_hh_vacancy("2"))

    batch_id = repository.create_batch(["1", "2"])

    assert [item.id for item in repository.list_batch(batch_id)] == ["1", "2"]
    assert repository.latest_batch_id() == batch_id
