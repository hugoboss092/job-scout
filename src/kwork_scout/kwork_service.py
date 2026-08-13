from dataclasses import dataclass

from kwork_scout.storage import ProjectRepository


@dataclass
class KworkScanStats:
    received: int = 0
    notified: int = 0
    filtered: int = 0
    duplicates: int = 0
    failed: int = 0


class KworkProjectScout:
    def __init__(self, client, repository: ProjectRepository, notifier, analyzer) -> None:
        self.client = client
        self.repository = repository
        self.notifier = notifier
        self.analyzer = analyzer
        self.repository.initialize()

    def scan(self) -> KworkScanStats:
        projects = self.client.search()
        stats = KworkScanStats(received=len(projects))
        pending = []
        for project in projects:
            inserted = self.repository.add_project(project)
            stored = self.repository.get_project(project.source_id)
            if not inserted and stored and stored.status in {"notified", "skipped"}:
                stats.duplicates += 1
                continue
            try:
                self.repository.set_status(project.source_id, "analyzing")
                analysis = self.analyzer.analyze(project)
                if analysis.verdict == "skip":
                    self.repository.set_status(
                        project.source_id,
                        "skipped",
                        analysis.model_dump_json(),
                    )
                    stats.filtered += 1
                    continue
                self.repository.set_status(
                    project.source_id,
                    "analyzing",
                    analysis.model_dump_json(),
                )
                pending.append(project)
            except Exception:
                self.repository.set_status(project.source_id, "failed")
                stats.failed += 1

        if pending:
            try:
                batch_id = self.repository.create_batch(
                    [project.source_id for project in pending]
                )
                # Telegram may accept a message even if the HTTP response is lost.
                # Mark first so an uncertain delivery is never sent as a duplicate.
                for project in pending:
                    self.repository.set_status(project.source_id, "notified")
                self.notifier.send_new_projects(batch_id=batch_id, count=len(pending))
                stats.notified = len(pending)
            except Exception:
                stats.failed += len(pending)
        return stats
