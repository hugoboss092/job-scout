from kwork_scout.hh_client import HHSearchResult
from kwork_scout.hh_models import HHSearchFilters
from kwork_scout.hh_service import HHVacancyScout
from kwork_scout.hh_storage import HHVacancyRepository

from test_hh_storage import sample_hh_vacancy


def test_hh_scan_sends_every_new_vacancy_and_skips_duplicates(tmp_path) -> None:
    class FakeHHClient:
        def search(self, filters):
            return HHSearchResult(
                found=2,
                vacancies=[sample_hh_vacancy("1"), sample_hh_vacancy("2")],
            )

    class FakeNotifier:
        def __init__(self):
            self.batches = []

        def send_new_vacancies(self, batch_id, count):
            self.batches.append((batch_id, count))

    repository = HHVacancyRepository(tmp_path / "scout.db")
    notifier = FakeNotifier()
    scout = HHVacancyScout(FakeHHClient(), repository, notifier)
    filters = HHSearchFilters(text="Python")

    first = scout.scan(filters)
    second = scout.scan(filters)

    assert first.received == 2
    assert first.notified == 2
    assert first.duplicates == 0
    assert second.notified == 0
    assert second.duplicates == 2
    assert len(notifier.batches) == 1
    batch_id, count = notifier.batches[0]
    assert count == 2
    assert [item.id for item in repository.list_batch(batch_id)] == ["1", "2"]


def test_hh_scan_sends_only_vacancies_accepted_by_matcher(tmp_path) -> None:
    class FakeHHClient:
        def search(self, filters):
            return HHSearchResult(
                found=2,
                vacancies=[sample_hh_vacancy("1"), sample_hh_vacancy("2")],
            )

    class FakeNotifier:
        def __init__(self):
            self.batches = []

        def send_new_vacancies(self, batch_id, count):
            self.batches.append((batch_id, count))

    class OnlyFirstVacancy:
        def accepts(self, vacancy):
            return vacancy.id == "1"

    repository = HHVacancyRepository(tmp_path / "scout.db")
    notifier = FakeNotifier()
    scout = HHVacancyScout(
        FakeHHClient(),
        repository,
        notifier,
        matcher=OnlyFirstVacancy(),
    )

    stats = scout.scan(HHSearchFilters(text="Python"))

    assert stats.received == 2
    assert stats.filtered == 1
    assert stats.notified == 1
    assert len(notifier.batches) == 1
    batch_id, count = notifier.batches[0]
    assert count == 1
    assert [item.id for item in repository.list_batch(batch_id)] == ["1"]


def test_hh_digest_does_not_include_previously_stored_filtered_vacancies(tmp_path) -> None:
    class FakeHHClient:
        def search(self, filters):
            return HHSearchResult(
                found=1,
                vacancies=[sample_hh_vacancy("new")],
            )

    class FakeNotifier:
        def __init__(self):
            self.batches = []

        def send_new_vacancies(self, batch_id, count):
            self.batches.append((batch_id, count))

    class RejectOldVacancy:
        def accepts(self, vacancy):
            return vacancy.id != "old"

    repository = HHVacancyRepository(tmp_path / "scout.db")
    repository.initialize()
    repository.add(sample_hh_vacancy("old"))
    repository.mark_notified("old")
    notifier = FakeNotifier()
    scout = HHVacancyScout(
        FakeHHClient(),
        repository,
        notifier,
        matcher=RejectOldVacancy(),
    )

    scout.scan(HHSearchFilters(text="Python"))

    batch_id, count = notifier.batches[0]
    assert count == 1
    assert [item.id for item in repository.list_batch(batch_id)] == ["new"]
