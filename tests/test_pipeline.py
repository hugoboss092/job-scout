from email.message import EmailMessage

from kwork_scout.imap_source import InboundEmail
from kwork_scout.models import ProjectAnalysis
from kwork_scout.pipeline import ScoutPipeline
from kwork_scout.storage import ProjectRepository


def make_project_email() -> bytes:
    message = EmailMessage()
    message["From"] = "Kwork <news@kwork.ru>"
    message["Subject"] = "Новый проект: Telegram-бот"
    message["Message-ID"] = "<project-123@kwork.ru>"
    message.set_content(
        "Нужен Telegram-бот\nБюджет: 5 000 ₽\nhttps://kwork.ru/projects/123/view"
    )
    return message.as_bytes()


def test_pipeline_analyzes_notifies_and_deduplicates(tmp_path) -> None:
    class FakeSource:
        def __init__(self) -> None:
            self.seen = []

        def fetch_unseen(self):
            return [InboundEmail(uid="7", raw=make_project_email())]

        def mark_seen(self, uid):
            self.seen.append(uid)

    class FakeAnalyzer:
        def __init__(self) -> None:
            self.calls = 0

        def analyze(self, project):
            self.calls += 1
            return ProjectAnalysis(
                is_programming_project=True,
                score=80,
                verdict="apply",
                priority="normal",
                short_reason="Подходящий проект.",
            )

    class FakeNotifier:
        def __init__(self) -> None:
            self.projects = []

        def send(self, project, analysis):
            self.projects.append((project, analysis))

    source = FakeSource()
    analyzer = FakeAnalyzer()
    notifier = FakeNotifier()
    repository = ProjectRepository(tmp_path / "scout.db")
    pipeline = ScoutPipeline(source, analyzer, notifier, repository)

    first = pipeline.run_once()
    second = pipeline.run_once()

    assert first.notified == 1
    assert second.notified == 0
    assert second.duplicates == 1
    assert analyzer.calls == 1
    assert len(notifier.projects) == 1
    assert source.seen == ["7", "7"]
    assert repository.get_project("project-123@kwork.ru").status == "notified"


def test_pipeline_does_not_notify_about_skipped_project(tmp_path) -> None:
    class FakeSource:
        def fetch_unseen(self):
            return [InboundEmail(uid="8", raw=make_project_email())]

        def mark_seen(self, uid):
            pass

    class SkipAnalyzer:
        def analyze(self, project):
            return ProjectAnalysis(
                is_programming_project=False,
                score=10,
                verdict="skip",
                priority="low",
                short_reason="Не относится к программированию.",
            )

    class FailingNotifier:
        def send(self, project, analysis):
            raise AssertionError("Пропущенный проект не должен отправляться")

    repository = ProjectRepository(tmp_path / "scout.db")

    stats = ScoutPipeline(
        FakeSource(), SkipAnalyzer(), FailingNotifier(), repository
    ).run_once()

    assert stats.skipped == 1
    assert stats.notified == 0
    assert repository.get_project("project-123@kwork.ru").status == "skipped"


def test_pipeline_processes_telegram_actions_and_records_scan_time(tmp_path) -> None:
    class EmptySource:
        def fetch_unseen(self):
            return []

    class InteractionHandler:
        def __init__(self):
            self.calls = 0

        def process_updates(self):
            self.calls += 1

    handler = InteractionHandler()
    repository = ProjectRepository(tmp_path / "scout.db")
    pipeline = ScoutPipeline(
        EmptySource(),
        analyzer=object(),
        notifier=object(),
        repository=repository,
        interaction_handler=handler,
    )

    pipeline.run_once()

    assert handler.calls == 1
    assert repository.get_meta("last_scan") is not None


def test_telegram_search_request_runs_one_scan_and_sends_result(tmp_path) -> None:
    class EmptySource:
        def __init__(self):
            self.calls = 0

        def fetch_unseen(self):
            self.calls += 1
            return []

    class InteractionResult:
        scan_requested = True
        scan_message_id = 80

    class InteractionHandler:
        def __init__(self):
            self.result = None
            self.message_id = None

        def process_updates(self):
            return InteractionResult()

        def send_scan_result(self, stats, message_id=None):
            self.result = stats
            self.message_id = message_id

    source = EmptySource()
    handler = InteractionHandler()
    repository = ProjectRepository(tmp_path / "scout.db")
    pipeline = ScoutPipeline(
        source,
        analyzer=object(),
        notifier=object(),
        repository=repository,
        interaction_handler=handler,
    )

    stats = pipeline.run_once()

    assert source.calls == 1
    assert handler.result is stats
    assert handler.message_id == 80


def test_telegram_listener_does_not_scan_until_search_is_requested(tmp_path) -> None:
    class EmptySource:
        def __init__(self):
            self.calls = 0

        def fetch_unseen(self):
            self.calls += 1
            return []

    class InteractionResult:
        scan_requested = False

    class InteractionHandler:
        def process_updates(self):
            return InteractionResult()

    source = EmptySource()
    pipeline = ScoutPipeline(
        source,
        analyzer=object(),
        notifier=object(),
        repository=ProjectRepository(tmp_path / "scout.db"),
        interaction_handler=InteractionHandler(),
    )

    result = pipeline.process_telegram_once()

    assert result is None
    assert source.calls == 0


def test_telegram_listener_repeats_active_search_after_interval(tmp_path) -> None:
    class EmptySource:
        def __init__(self):
            self.calls = 0

        def fetch_unseen(self):
            self.calls += 1
            return []

    class InteractionResult:
        scan_requested = False

    class InteractionHandler:
        def __init__(self):
            self.results = 0

        def process_updates(self):
            return InteractionResult()

        def send_scan_result(self, stats):
            self.results += 1

    now = [100.0]
    source = EmptySource()
    repository = ProjectRepository(tmp_path / "scout.db")
    handler = InteractionHandler()
    pipeline = ScoutPipeline(
        source,
        analyzer=object(),
        notifier=object(),
        repository=repository,
        interaction_handler=handler,
        poll_interval_seconds=180,
        clock=lambda: now[0],
    )
    repository.set_meta("search_active", "1")

    pipeline.process_telegram_once()
    now[0] = 200.0
    pipeline.process_telegram_once()
    now[0] = 280.0
    pipeline.process_telegram_once()

    assert source.calls == 2
    assert handler.results == 0


def test_hh_search_request_runs_hh_scan_and_edits_same_message(tmp_path) -> None:
    class EmptySource:
        def fetch_unseen(self):
            return []

    class InteractionResult:
        scan_requested = False
        hh_scan_requested = True
        hh_scan_message_id = 90

    class InteractionHandler:
        def __init__(self):
            self.hh_result = None
            self.message_id = None

        def process_updates(self):
            return InteractionResult()

        def send_hh_scan_result(self, stats, message_id=None):
            self.hh_result = stats
            self.message_id = message_id

    class HHScout:
        def __init__(self):
            self.calls = 0

        def scan(self, filters):
            self.calls += 1
            return type(
                "HHStats",
                (),
                {"received": 3, "notified": 2, "duplicates": 1, "failed": 0},
            )()

    handler = InteractionHandler()
    hh_scout = HHScout()
    repository = ProjectRepository(tmp_path / "scout.db")
    pipeline = ScoutPipeline(
        EmptySource(),
        analyzer=object(),
        notifier=object(),
        repository=repository,
        interaction_handler=handler,
        hh_scout=hh_scout,
        hh_filters=object(),
    )

    pipeline.process_telegram_once()

    assert hh_scout.calls == 1
    assert handler.hh_result.received == 3
    assert handler.message_id == 90
    assert repository.get_meta("hh_last_scan") is not None


def test_hh_api_error_is_shown_without_stopping_telegram_listener(tmp_path) -> None:
    class EmptySource:
        def fetch_unseen(self):
            return []

    class InteractionResult:
        scan_requested = False
        hh_scan_requested = True
        hh_scan_message_id = 91

    class InteractionHandler:
        def __init__(self):
            self.error_message_id = None

        def process_updates(self):
            return InteractionResult()

        def send_hh_scan_error(self, message_id=None):
            self.error_message_id = message_id

    class FailingHHScout:
        def scan(self, filters):
            raise RuntimeError("403 Forbidden")

    handler = InteractionHandler()
    repository = ProjectRepository(tmp_path / "scout.db")
    pipeline = ScoutPipeline(
        EmptySource(),
        analyzer=object(),
        notifier=object(),
        repository=repository,
        interaction_handler=handler,
        hh_scout=FailingHHScout(),
        hh_filters=object(),
    )

    result = pipeline.process_telegram_once()

    assert result is None
    assert handler.error_message_id == 91


def test_kwork_search_request_uses_direct_scout_instead_of_mail(tmp_path) -> None:
    class MailSource:
        def fetch_unseen(self):
            raise AssertionError("Direct Kwork search must not read email")

    class InteractionResult:
        scan_requested = True
        scan_message_id = 92
        hh_scan_requested = False

    class InteractionHandler:
        def __init__(self):
            self.result = None
            self.message_id = None

        def process_updates(self):
            return InteractionResult()

        def send_scan_result(self, stats, message_id=None):
            self.result = stats
            self.message_id = message_id

    class KworkScout:
        def __init__(self):
            self.calls = 0

        def scan(self):
            self.calls += 1
            return type(
                "KworkStats",
                (),
                {
                    "received": 8,
                    "filtered": 5,
                    "notified": 3,
                    "duplicates": 0,
                    "failed": 0,
                },
            )()

    handler = InteractionHandler()
    kwork_scout = KworkScout()
    repository = ProjectRepository(tmp_path / "scout.db")
    pipeline = ScoutPipeline(
        MailSource(),
        analyzer=object(),
        notifier=object(),
        repository=repository,
        interaction_handler=handler,
        kwork_scout=kwork_scout,
    )

    result = pipeline.process_telegram_once()

    assert result.received == 8
    assert kwork_scout.calls == 1
    assert handler.result is result
    assert handler.message_id == 92
    assert repository.get_meta("last_scan") is not None


def test_kwork_browser_error_is_shown_without_stopping_telegram_listener(tmp_path) -> None:
    class InteractionResult:
        scan_requested = True
        scan_message_id = 93
        hh_scan_requested = False

    class InteractionHandler:
        def __init__(self):
            self.error_message_id = None

        def process_updates(self):
            return InteractionResult()

        def send_scan_error(self, message_id=None):
            self.error_message_id = message_id

    class FailingKworkScout:
        def scan(self):
            raise RuntimeError("Kwork requested a CAPTCHA")

    handler = InteractionHandler()
    repository = ProjectRepository(tmp_path / "scout.db")
    pipeline = ScoutPipeline(
        source=object(),
        analyzer=object(),
        notifier=object(),
        repository=repository,
        interaction_handler=handler,
        kwork_scout=FailingKworkScout(),
    )
    repository.set_meta("search_active", "1")

    result = pipeline.process_telegram_once()

    assert result is None
    assert handler.error_message_id == 93
    assert repository.get_meta("search_active") == "0"


def test_run_once_uses_direct_kwork_scout_when_configured(tmp_path) -> None:
    class MailSource:
        def fetch_unseen(self):
            raise AssertionError("run-once must use direct Kwork search")

    class KworkScout:
        def scan(self):
            return type(
                "KworkStats",
                (),
                {
                    "received": 12,
                    "filtered": 7,
                    "notified": 5,
                    "duplicates": 0,
                    "failed": 0,
                },
            )()

    repository = ProjectRepository(tmp_path / "scout.db")
    pipeline = ScoutPipeline(
        MailSource(),
        analyzer=object(),
        notifier=object(),
        repository=repository,
        kwork_scout=KworkScout(),
    )

    result = pipeline.run_once()

    assert result.received == 12
    assert repository.get_meta("last_scan") is not None
