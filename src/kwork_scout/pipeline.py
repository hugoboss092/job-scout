from dataclasses import dataclass
from datetime import datetime
import time
from typing import Any

from kwork_scout.email_parser import KworkEmailParser
from kwork_scout.storage import ProjectRepository


@dataclass
class ScanStats:
    emails: int = 0
    projects: int = 0
    notified: int = 0
    skipped: int = 0
    duplicates: int = 0
    failed: int = 0


class ScoutPipeline:
    def __init__(
        self,
        source: Any,
        analyzer: Any,
        notifier: Any,
        repository: ProjectRepository,
        parser: KworkEmailParser | None = None,
        interaction_handler: Any | None = None,
        poll_interval_seconds: int = 180,
        clock: Any = time.monotonic,
        hh_scout: Any | None = None,
        hh_filters: Any | None = None,
        hh_poll_interval_seconds: int = 300,
        kwork_scout: Any | None = None,
    ) -> None:
        self.source = source
        self.analyzer = analyzer
        self.notifier = notifier
        self.repository = repository
        self.parser = parser or KworkEmailParser()
        self.interaction_handler = interaction_handler
        self.poll_interval_seconds = poll_interval_seconds
        self.clock = clock
        self._next_search_at: float | None = None
        self.hh_scout = hh_scout
        self.hh_filters = hh_filters
        self.hh_poll_interval_seconds = hh_poll_interval_seconds
        self._next_hh_search_at: float | None = None
        self.kwork_scout = kwork_scout
        self.repository.initialize()

    def run_once(self) -> Any:
        if self.kwork_scout is not None:
            stats = self.kwork_scout.scan()
            self.repository.set_meta("last_scan", datetime.now().strftime("%H:%M"))
            return stats
        interaction_errors = 0
        try:
            stats = self.process_telegram_once()
        except Exception:
            stats = None
            interaction_errors = 1
        if stats is None:
            stats = self.scan_mail()
        stats.failed += interaction_errors
        return stats

    def process_telegram_once(self) -> ScanStats | None:
        if self.interaction_handler is None:
            return None
        interaction_result = self.interaction_handler.process_updates()
        now = self.clock()
        self._process_hh_search(interaction_result, now)
        search_active = self.repository.get_meta("search_active") == "1"
        scan_requested = getattr(interaction_result, "scan_requested", False)
        scan_due = search_active and (
            self._next_search_at is None or now >= self._next_search_at
        )
        if not scan_requested and not scan_due:
            return None
        if self.kwork_scout is not None:
            try:
                stats = self.kwork_scout.scan()
            except Exception:
                self.repository.set_meta("search_active", "0")
                self._next_search_at = None
                self.interaction_handler.send_scan_error(
                    getattr(interaction_result, "scan_message_id", None)
                    if scan_requested
                    else None
                )
                return None
        else:
            stats = self.scan_mail()
        self.repository.set_meta("last_scan", datetime.now().strftime("%H:%M"))
        self._next_search_at = now + self.poll_interval_seconds
        if scan_requested:
            self.interaction_handler.send_scan_result(
                stats,
                getattr(interaction_result, "scan_message_id", None),
            )
        return stats

    def _process_hh_search(self, interaction_result: Any, now: float) -> None:
        if self.hh_scout is None or self.hh_filters is None:
            return
        active = self.repository.get_meta("hh_search_active") == "1"
        requested = getattr(interaction_result, "hh_scan_requested", False)
        due = active and (
            self._next_hh_search_at is None or now >= self._next_hh_search_at
        )
        if not requested and not due:
            return
        try:
            stats = self.hh_scout.scan(self.hh_filters)
        except Exception:
            self.repository.set_meta("hh_search_active", "0")
            self._next_hh_search_at = None
            self.interaction_handler.send_hh_scan_error(
                getattr(interaction_result, "hh_scan_message_id", None)
                if requested
                else None
            )
            return
        self._next_hh_search_at = now + self.hh_poll_interval_seconds
        self.repository.set_meta("hh_last_scan", datetime.now().strftime("%H:%M"))
        if requested:
            self.interaction_handler.send_hh_scan_result(
                stats,
                getattr(interaction_result, "hh_scan_message_id", None),
            )

    def scan_mail(self) -> ScanStats:
        messages = self.source.fetch_unseen()
        stats = ScanStats(emails=len(messages))

        for message in messages:
            message_succeeded = True
            projects = self.parser.parse_all(message.raw)
            stats.projects += len(projects)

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
                        stats.skipped += 1
                        continue
                    self.notifier.send(project, analysis)
                    self.repository.set_status(
                        project.source_id,
                        "notified",
                        analysis.model_dump_json(),
                    )
                    stats.notified += 1
                except Exception:
                    self.repository.set_status(project.source_id, "failed")
                    stats.failed += 1
                    message_succeeded = False

            if message_succeeded:
                self.source.mark_seen(message.uid)

        self.repository.set_meta("last_scan", datetime.now().strftime("%H:%M"))
        return stats
