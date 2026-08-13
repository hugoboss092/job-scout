from kwork_scout.hh_models import HHScanStats, HHSearchFilters
from kwork_scout.hh_storage import HHVacancyRepository


class HHVacancyScout:
    def __init__(
        self,
        client,
        repository: HHVacancyRepository,
        notifier,
        matcher=None,
    ) -> None:
        self.client = client
        self.repository = repository
        self.notifier = notifier
        self.matcher = matcher
        self.repository.initialize()

    def scan(self, filters: HHSearchFilters) -> HHScanStats:
        result = self.client.search(filters)
        stats = HHScanStats(received=len(result.vacancies))
        pending = []
        for vacancy in result.vacancies:
            if self.matcher is not None and not self.matcher.accepts(vacancy):
                stats.filtered += 1
                continue
            inserted = self.repository.add(vacancy)
            stored = self.repository.get(vacancy.id)
            if not inserted and stored and stored.notified:
                stats.duplicates += 1
                continue
            pending.append(vacancy)

        if pending:
            try:
                batch_id = self.repository.create_batch(
                    [vacancy.id for vacancy in pending]
                )
                self.notifier.send_new_vacancies(
                    batch_id=batch_id,
                    count=len(pending),
                )
                for vacancy in pending:
                    self.repository.mark_notified(vacancy.id)
                stats.notified = len(pending)
            except Exception:
                stats.failed = len(pending)
        return stats
