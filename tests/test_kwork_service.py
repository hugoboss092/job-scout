from kwork_scout.kwork_service import KworkProjectScout
from kwork_scout.models import ProjectAnalysis, ProjectCandidate
from kwork_scout.storage import ProjectRepository


def sample_project(source_id: str) -> ProjectCandidate:
    return ProjectCandidate(
        source_id=source_id,
        title=f"Python-проект {source_id}",
        description="Разработка Telegram-бота и REST API",
        budget="до 10 000 ₽",
        url=f"https://kwork.ru/projects/{source_id}",
    )


class FakeClient:
    def search(self):
        return [sample_project("1"), sample_project("2")]


class SelectiveAnalyzer:
    def analyze(self, project):
        accepted = project.source_id == "1"
        return ProjectAnalysis(
            is_programming_project=accepted,
            score=85 if accepted else 10,
            verdict="apply" if accepted else "skip",
            priority="hot" if accepted else "low",
            short_reason="Подходит" if accepted else "Не подходит",
        )


class FakeNotifier:
    def __init__(self):
        self.batches = []

    def send_new_projects(self, batch_id, count):
        self.batches.append((batch_id, count))


def test_kwork_scan_sends_one_batch_with_only_new_suitable_projects(tmp_path) -> None:
    repository = ProjectRepository(tmp_path / "scout.db")
    notifier = FakeNotifier()
    scout = KworkProjectScout(
        FakeClient(),
        repository,
        notifier,
        analyzer=SelectiveAnalyzer(),
    )

    first = scout.scan()
    second = scout.scan()

    assert first.received == 2
    assert first.filtered == 1
    assert first.notified == 1
    assert first.duplicates == 0
    assert second.notified == 0
    assert second.duplicates == 2
    assert len(notifier.batches) == 1
    batch_id, count = notifier.batches[0]
    assert count == 1
    assert [item.source_id for item in repository.list_batch(batch_id)] == ["1"]
    assert repository.get_project("1").status == "notified"
    assert repository.get_project("2").status == "skipped"


def test_kwork_scan_does_not_repeat_batch_after_uncertain_telegram_delivery(tmp_path) -> None:
    class OneProjectClient:
        def search(self):
            return [sample_project("1")]

    class AcceptAnalyzer:
        def analyze(self, project):
            return ProjectAnalysis(
                is_programming_project=True,
                score=80,
                verdict="apply",
                priority="hot",
            )

    class TimeoutNotifier:
        def __init__(self):
            self.calls = 0

        def send_new_projects(self, batch_id, count):
            self.calls += 1
            raise TimeoutError("Telegram response was lost")

    repository = ProjectRepository(tmp_path / "scout.db")
    notifier = TimeoutNotifier()
    scout = KworkProjectScout(
        OneProjectClient(), repository, notifier, analyzer=AcceptAnalyzer()
    )

    first = scout.scan()
    second = scout.scan()

    assert first.failed == 1
    assert second.duplicates == 1
    assert notifier.calls == 1
    assert repository.get_project("1").status == "notified"
