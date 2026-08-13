from types import SimpleNamespace

from kwork_scout.cli import build_pipeline, main
from kwork_scout.config import Settings
from kwork_scout.rules_analyzer import RuleBasedProjectAnalyzer
from kwork_scout.telegram_controller import TelegramController
from kwork_scout.hh_service import HHVacancyScout
from kwork_scout.kwork_service import KworkProjectScout


def test_run_once_command_executes_one_scan(capsys) -> None:
    class FakePipeline:
        def __init__(self) -> None:
            self.calls = 0

        def run_once(self):
            self.calls += 1
            return SimpleNamespace(
                emails=1, projects=2, notified=1, skipped=0, duplicates=1, failed=0
            )

    pipeline = FakePipeline()

    exit_code = main(
        ["--env-file", "custom.env", "run-once"],
        settings_loader=lambda path: {"env_file": path},
        pipeline_factory=lambda settings: pipeline,
    )

    assert exit_code == 0
    assert pipeline.calls == 1
    assert "отправлено: 1" in capsys.readouterr().out


def test_run_once_command_prints_direct_kwork_stats(capsys) -> None:
    class FakePipeline:
        def run_once(self):
            return SimpleNamespace(
                received=36,
                filtered=20,
                notified=6,
                duplicates=10,
                failed=0,
            )

    exit_code = main(
        ["run-once"],
        settings_loader=lambda path: object(),
        pipeline_factory=lambda settings: FakePipeline(),
    )

    assert exit_code == 0
    output = capsys.readouterr().out
    assert "Просмотрено объявлений: 36" in output
    assert "новых подходящих: 6" in output


def test_build_pipeline_uses_rules_without_openai(tmp_path) -> None:
    settings = Settings(
        imap_host="imap.example.com",
        imap_username="user@example.com",
        imap_password="mail-secret",
        telegram_bot_token="bot-secret",
        telegram_chat_id="12345",
        database_path=tmp_path / "scout.db",
    )

    pipeline = build_pipeline(settings)

    assert isinstance(pipeline.analyzer, RuleBasedProjectAnalyzer)
    assert isinstance(pipeline.interaction_handler, TelegramController)
    assert isinstance(pipeline.hh_scout, HHVacancyScout)
    assert isinstance(pipeline.kwork_scout, KworkProjectScout)


def test_telegram_command_listens_without_automatic_mail_scan(monkeypatch) -> None:
    class FakePipeline:
        def __init__(self) -> None:
            self.calls = 0

        def process_telegram_once(self):
            self.calls += 1
            if self.calls == 2:
                raise KeyboardInterrupt

    pipeline = FakePipeline()
    monkeypatch.setattr("kwork_scout.cli.time.sleep", lambda _: None)

    exit_code = main(
        ["telegram"],
        settings_loader=lambda path: object(),
        pipeline_factory=lambda settings: pipeline,
    )

    assert exit_code == 0
    assert pipeline.calls == 2
