from kwork_scout.models import ProjectCandidate
from kwork_scout.models import ProjectAnalysis
from kwork_scout.storage import ProjectRepository
from datetime import date, datetime


def sample_project() -> ProjectCandidate:
    return ProjectCandidate(
        source_id="project-123@kwork.ru",
        title="Разработать Telegram-бота",
        description="Нужен бот для записи клиентов",
        budget="до 5 000 ₽",
        deadline="3 дня",
        url="https://kwork.ru/projects/123/view",
    )


def test_project_is_saved_only_once(tmp_path) -> None:
    repository = ProjectRepository(tmp_path / "scout.db")
    repository.initialize()

    assert repository.add_project(sample_project()) is True
    assert repository.add_project(sample_project()) is False

    saved = repository.get_project("project-123@kwork.ru")
    assert saved is not None
    assert saved.title == "Разработать Telegram-бота"
    assert saved.status == "new"


def test_updates_project_status(tmp_path) -> None:
    repository = ProjectRepository(tmp_path / "scout.db")
    repository.initialize()
    repository.add_project(sample_project())

    repository.set_status("project-123@kwork.ru", "notified")

    assert repository.get_project("project-123@kwork.ru").status == "notified"


def test_calculates_daily_dashboard_statistics(tmp_path) -> None:
    now = datetime(2026, 7, 23, 10, 30)
    repository = ProjectRepository(tmp_path / "scout.db", now_provider=lambda: now)
    repository.initialize()
    suitable = sample_project()
    filtered = sample_project().model_copy(update={"source_id": "project-456@kwork.ru"})
    analysis = ProjectAnalysis(
        is_programming_project=True,
        score=88,
        verdict="apply",
        priority="hot",
    )

    repository.add_project(suitable)
    repository.set_status(suitable.source_id, "notified", analysis.model_dump_json())
    repository.set_decision(suitable.source_id, "responded")
    repository.add_project(filtered)
    repository.set_status(filtered.source_id, "skipped")

    stats = repository.get_daily_stats(date(2026, 7, 23))

    assert stats.received == 2
    assert stats.suitable == 1
    assert stats.auto_skipped == 1
    assert stats.responded == 1
    assert stats.rejected == 0
    assert stats.pending == 0
    assert stats.hot == 1
    assert stats.average_score == 88


def test_returns_recent_suitable_projects_newest_first(tmp_path) -> None:
    moments = iter(
        [
            datetime(2026, 7, 23, 10, 0),
            datetime(2026, 7, 23, 11, 0),
            datetime(2026, 7, 23, 12, 0),
        ]
    )
    repository = ProjectRepository(tmp_path / "scout.db", now_provider=lambda: next(moments))
    repository.initialize()
    first = sample_project().model_copy(update={"source_id": "1", "title": "Первый"})
    skipped = sample_project().model_copy(update={"source_id": "2", "title": "Пропущенный"})
    latest = sample_project().model_copy(update={"source_id": "3", "title": "Последний"})

    repository.add_project(first)
    repository.set_status(first.source_id, "notified")
    repository.add_project(skipped)
    repository.set_status(skipped.source_id, "skipped")
    repository.add_project(latest)
    repository.set_status(latest.source_id, "notified")

    projects = repository.get_recent_projects(limit=5)

    assert [project.source_id for project in projects] == ["3", "1"]


def test_repository_stores_exact_projects_in_each_new_batch(tmp_path) -> None:
    repository = ProjectRepository(tmp_path / "scout.db")
    repository.initialize()
    first = sample_project().model_copy(update={"source_id": "1", "title": "Первый"})
    second = sample_project().model_copy(update={"source_id": "2", "title": "Второй"})
    repository.add_project(first)
    repository.add_project(second)

    batch_id = repository.create_batch(["2", "1"])

    assert [item.source_id for item in repository.list_batch(batch_id)] == ["2", "1"]
    assert repository.latest_batch_id() == batch_id
