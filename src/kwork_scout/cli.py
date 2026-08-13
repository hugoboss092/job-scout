import argparse
import time
from collections.abc import Callable, Sequence
from typing import Any

from kwork_scout.analyzer import OpenAIProjectAnalyzer
from kwork_scout.config import Settings
from kwork_scout.imap_source import ImapEmailSource
from kwork_scout.pipeline import ScoutPipeline
from kwork_scout.rules_analyzer import RuleBasedProjectAnalyzer
from kwork_scout.storage import ProjectRepository
from kwork_scout.telegram import TelegramNotifier
from kwork_scout.telegram_controller import TelegramController
from kwork_scout.hh_browser_client import HHBrowserClient
from kwork_scout.hh_matcher import HHRuleMatcher
from kwork_scout.hh_models import HHSearchFilters
from kwork_scout.hh_service import HHVacancyScout
from kwork_scout.hh_storage import HHVacancyRepository
from kwork_scout.hh_telegram import HHTelegramNotifier
from kwork_scout.kwork_browser_client import KworkBrowserClient
from kwork_scout.kwork_service import KworkProjectScout


def build_pipeline(settings: Settings) -> ScoutPipeline:
    source = ImapEmailSource(
        settings.imap_host,
        settings.imap_username,
        settings.imap_password,
        folder=settings.imap_folder,
        port=settings.imap_port,
    )
    if settings.analyzer_mode == "openai":
        from openai import OpenAI

        analyzer = OpenAIProjectAnalyzer(
            OpenAI(api_key=settings.openai_api_key),
            model=settings.openai_model,
        )
    else:
        analyzer = RuleBasedProjectAnalyzer()
    notifier = TelegramNotifier(
        settings.telegram_bot_token,
        settings.telegram_chat_id,
    )
    repository = ProjectRepository(settings.database_path)
    kwork_scout = KworkProjectScout(
        KworkBrowserClient(
            settings.kwork_user_agent,
            max_pages=settings.kwork_max_pages,
            browser_channel=settings.kwork_browser_channel,
        ),
        repository,
        notifier,
        analyzer=analyzer,
    )
    hh_repository = HHVacancyRepository(settings.database_path)
    hh_scout = HHVacancyScout(
        HHBrowserClient(
            settings.hh_user_agent,
            max_pages=settings.hh_max_pages,
            browser_channel=settings.hh_browser_channel,
        ),
        hh_repository,
        HHTelegramNotifier(
            settings.telegram_bot_token,
            settings.telegram_chat_id,
        ),
        matcher=HHRuleMatcher(),
    )
    hh_filters = HHSearchFilters(
        text=settings.hh_search_text,
        area=settings.hh_area,
        schedule=settings.hh_schedule,
        salary=settings.hh_salary,
        per_page=settings.hh_per_page,
    )
    controller = TelegramController(
        settings.telegram_bot_token,
        settings.telegram_chat_id,
        repository,
        hh_repository=hh_repository,
    )
    return ScoutPipeline(
        source,
        analyzer,
        notifier,
        repository,
        interaction_handler=controller,
        poll_interval_seconds=settings.poll_interval_seconds,
        hh_scout=hh_scout,
        hh_filters=hh_filters,
        hh_poll_interval_seconds=settings.hh_poll_interval_seconds,
        kwork_scout=kwork_scout,
    )


def _print_stats(stats: Any) -> None:
    if hasattr(stats, "received"):
        print(
            "Просмотрено объявлений: {received}; новых подходящих: {notified}; "
            "отсеяно: {filtered}; дубликатов: {duplicates}; ошибок: {failed}".format(
                **vars(stats)
            )
        )
        return
    print(
        "Проверено писем: {emails}; проектов: {projects}; "
        "отправлено: {notified}; пропущено: {skipped}; "
        "дубликатов: {duplicates}; ошибок: {failed}".format(
            **vars(stats)
        )
    )


def main(
    argv: Sequence[str] | None = None,
    settings_loader: Callable[[str], Any] = Settings.load,
    pipeline_factory: Callable[[Any], Any] = build_pipeline,
) -> int:
    parser = argparse.ArgumentParser(
        prog="kwork-scout",
        description="Поиск проектов Kwork и вакансий HH.ru с отправкой в Telegram",
    )
    parser.add_argument("--env-file", default=".env", help="Путь к файлу настроек")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("run-once", help="Проверить Kwork один раз")
    subparsers.add_parser("watch", help="Проверять Kwork постоянно")
    subparsers.add_parser(
        "telegram",
        help="Ждать команд Telegram и запускать поиск по кнопке",
    )
    args = parser.parse_args(argv)

    try:
        settings = settings_loader(args.env_file)
        pipeline = pipeline_factory(settings)
        if args.command == "run-once":
            _print_stats(pipeline.run_once())
            return 0

        if args.command == "telegram":
            while True:
                pipeline.process_telegram_once()
                time.sleep(1)

        while True:
            _print_stats(pipeline.run_once())
            time.sleep(settings.poll_interval_seconds)
    except KeyboardInterrupt:
        print("Kwork Scout остановлен")
        return 0
    except (ValueError, OSError) as error:
        parser.error(str(error))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
