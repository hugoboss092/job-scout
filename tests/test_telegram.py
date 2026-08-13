from kwork_scout.models import ProjectAnalysis, ProjectCandidate
from kwork_scout.storage import DailyStats
from kwork_scout.telegram import (
    TelegramNotifier,
    build_kwork_batch_keyboard,
    build_kwork_new_summary_keyboard,
    build_kwork_selected_project_keyboard,
    build_main_menu_keyboard,
    format_dashboard,
    format_kwork_batch,
    format_kwork_new_summary,
    format_kwork_selected_project,
    format_main_menu,
    format_project_list,
    format_scan_result,
    format_scan_error,
    build_source_menu_keyboard,
    format_source_menu,
)
from kwork_scout.pipeline import ScanStats
from kwork_scout.kwork_service import KworkScanStats


def test_sends_escaped_project_analysis_to_telegram() -> None:
    class FakeResponse:
        def raise_for_status(self) -> None:
            pass

    class FakeClient:
        def __init__(self) -> None:
            self.url = None
            self.json = None

        def post(self, url, json):
            self.url = url
            self.json = json
            return FakeResponse()

    project = ProjectCandidate(
        source_id="123",
        title="Бот <CRM>",
        description="Интеграция",
        budget="10 000 ₽",
        url="https://kwork.ru/projects/123/view",
    )
    analysis = ProjectAnalysis(
        is_programming_project=True,
        score=91,
        verdict="apply",
        priority="hot",
        summary="Интеграция бота с CRM.",
        risks=["Не описан API"],
        questions_for_customer=["Есть документация API?"],
        application_draft="Предлагаю начать с проверки API.",
        short_reason="Хорошо соответствует специализации.",
    )
    client = FakeClient()

    TelegramNotifier("secret", "42", client=client).send(project, analysis)

    assert client.url == "https://api.telegram.org/botsecret/sendMessage"
    assert client.json["chat_id"] == "42"
    assert client.json["parse_mode"] == "HTML"
    assert client.json["text"].startswith("🎯 <b>Новая задача Kwork</b>")
    assert "🔥 <b>оценка 91/100</b>" in client.json["text"]
    assert "<b>Бот &lt;CRM&gt;</b> — 10 000 ₽" in client.json["text"]
    assert "📍 <i>Источник: Kwork</i>" in client.json["text"]
    assert "✉️ <i>Черновик отклика готов" in client.json["text"]

    keyboard = client.json["reply_markup"]["inline_keyboard"]
    assert [button["text"] for button in keyboard[0]] == [
        "📄 Текст",
        "💡 Детали",
        "✉️ Письмо",
    ]
    assert keyboard[0][2]["copy_text"]["text"] == analysis.application_draft
    assert keyboard[1] == [
        {"text": "✅ Откликнулся", "callback_data": "decision:responded:123"},
        {"text": "❌ Отклонить", "callback_data": "decision:rejected:123"},
    ]
    assert keyboard[2] == [
        {"text": "📊 Личный кабинет", "callback_data": "stats"},
        {"text": "🔗 Открыть заказ", "url": project.url},
    ]


def test_formats_daily_dashboard() -> None:
    stats = DailyStats(
        received=12,
        suitable=7,
        auto_skipped=5,
        responded=3,
        rejected=2,
        pending=2,
        hot=4,
        average_score=81.5,
    )

    message = format_dashboard(stats, last_check="23:40")

    assert message.startswith("📊 <b>Личный кабинет Kwork Scout</b>")
    assert "📥 Получено: <b>12</b>" in message
    assert "✅ Откликнулся: <b>3</b>" in message
    assert "❌ Отклонено: <b>2</b>" in message
    assert "📈 Конверсия в отклик: <b>42.9%</b>" in message
    assert "🕒 Последняя проверка: 23:40" in message


def test_formats_main_menu_with_two_sections_and_search_action() -> None:
    message = format_main_menu(last_check="23:40")
    keyboard = build_main_menu_keyboard()["inline_keyboard"]

    assert message.startswith("🧭 <b>Kwork Scout</b>")
    assert "Последняя проверка: 23:40" in message
    assert keyboard == [
        [
            {"text": "📁 Проекты", "callback_data": "menu:projects"},
            {"text": "📊 ЛК", "callback_data": "menu:dashboard"},
        ],
        [{"text": "🔎 Начать поиск", "callback_data": "scan:start"}],
        [{"text": "↩️ Все источники", "callback_data": "menu:home"}],
    ]


def test_main_menu_shows_stop_button_while_search_is_active() -> None:
    message = format_main_menu(last_check="23:40", search_active=True)
    keyboard = build_main_menu_keyboard(search_active=True)["inline_keyboard"]

    assert "Поиск включён" in message
    assert keyboard[1] == [
        {"text": "⏹ Остановить поиск", "callback_data": "scan:stop"}
    ]


def test_formats_recent_projects_and_scan_result() -> None:
    project = ProjectCandidate(
        source_id="123",
        title="Бот <CRM>",
        description="Интеграция",
        budget="10 000 ₽",
        url="https://kwork.ru/projects/123/view",
    )

    projects = format_project_list([project])
    result = format_scan_result(
        ScanStats(emails=2, projects=5, notified=3, skipped=2)
    )

    assert "Бот &lt;CRM&gt;" in projects
    assert "10 000 ₽" in projects
    assert "Найдено проектов: <b>5</b>" in result
    assert "Отправлено подходящих: <b>3</b>" in result


def test_empty_kwork_project_list_points_to_direct_site_search() -> None:
    message = format_project_list([])

    assert "просмотреть Kwork" in message
    assert "почт" not in message.casefold()


def test_formats_direct_kwork_scan_result() -> None:
    result = format_scan_result(
        KworkScanStats(received=60, notified=4, filtered=50, duplicates=6)
    )

    assert "Просмотрено объявлений: <b>60</b>" in result
    assert "Новых подходящих: <b>4</b>" in result
    assert "Отсеяно фильтром: <b>50</b>" in result


def test_formats_kwork_browser_error_without_suggesting_captcha_bypass() -> None:
    message = format_scan_error()

    assert "Kwork временно не отдал список проектов" in message
    assert "поиск остановлен" in message.casefold()
    assert "обойти" not in message.casefold()


def test_formats_source_menu_for_kwork_and_hh() -> None:
    message = format_source_menu()
    keyboard = build_source_menu_keyboard()["inline_keyboard"]

    assert message.startswith("🧭 <b>Job Scout</b>")
    assert keyboard == [[
        {"text": "🎯 Kwork", "callback_data": "source:kwork"},
        {"text": "💼 HH.ru", "callback_data": "source:hh"},
    ]]


def test_formats_new_kwork_projects_as_one_summary() -> None:
    message = format_kwork_new_summary(23)
    keyboard = build_kwork_new_summary_keyboard(batch_id=7, count=23)

    assert message.startswith("🆕 <b>23 новых проекта Kwork</b>")
    assert keyboard["inline_keyboard"][0][0] == {
        "text": "👀 Посмотреть (23)",
        "callback_data": "kwork:batch:7:0",
    }


def test_formats_kwork_batch_with_five_projects_per_page() -> None:
    projects = [
        ProjectCandidate(
            source_id=str(number),
            title=f"Проект {number}",
            description=f"Описание проекта {number}",
            budget=f"{number} 000 ₽",
            url=f"https://kwork.ru/projects/{number}",
        )
        for number in range(1, 8)
    ]

    message = format_kwork_batch(projects, batch_id=9, page=1)
    keyboard = build_kwork_batch_keyboard(
        batch_id=9,
        total=7,
        page=1,
        project_source_ids=[str(number) for number in range(1, 8)],
    )

    assert message.startswith("🆕 <b>Новые проекты Kwork — 7</b>")
    assert "Страница <b>2/2</b>" in message
    assert "projects/6" in message
    assert "projects/7" in message
    assert "projects/1" not in message
    assert keyboard["inline_keyboard"][0] == [
        {"text": "✉️ Отклик 6", "callback_data": "kwork:project:6:9:1"},
        {"text": "✉️ Отклик 7", "callback_data": "kwork:project:7:9:1"},
    ]
    assert keyboard["inline_keyboard"][1][0]["callback_data"] == "kwork:batch:9:0"


def test_notifier_sends_kwork_batch_summary() -> None:
    class FakeResponse:
        def raise_for_status(self):
            pass

    class FakeClient:
        def __init__(self):
            self.json = None

        def post(self, url, json):
            self.json = json
            return FakeResponse()

    client = FakeClient()

    TelegramNotifier("secret", "42", client=client).send_new_projects(11, 4)

    assert client.json["text"].startswith("🆕 <b>4 новых проекта Kwork</b>")
    assert client.json["reply_markup"]["inline_keyboard"][0][0][
        "callback_data"
    ] == "kwork:batch:11:0"


def test_selected_kwork_project_shows_ready_application_and_copy_button() -> None:
    project = ProjectCandidate(
        source_id="123",
        title="Telegram-бот",
        description="Нужно создать бота для записи клиентов",
        budget="15 000 ₽",
        url="https://kwork.ru/projects/123",
    )
    analysis = ProjectAnalysis(
        is_programming_project=True,
        score=85,
        verdict="apply",
        priority="hot",
        short_reason="Подходит по профилю.",
        application_draft="Здравствуйте! Готов сделать бота <под ключ>.",
    )

    message = format_kwork_selected_project(project, analysis)
    keyboard = build_kwork_selected_project_keyboard(
        project,
        analysis,
        batch_id=8,
        page=1,
    )["inline_keyboard"]

    assert "✉️ <b>Готовый отклик</b>" in message
    assert "Готов сделать бота &lt;под ключ&gt;" in message
    assert keyboard[0][0]["copy_text"]["text"] == analysis.application_draft
    assert keyboard[1][0]["callback_data"] == "kwork:decision:responded:123:8:1"
    assert keyboard[-1][1]["callback_data"] == "kwork:batch:8:1"


def test_selected_kwork_project_stays_within_telegram_message_limit() -> None:
    project = ProjectCandidate(
        source_id="123",
        title="Очень длинный проект <&> " * 500,
        description="Подробное описание <&> " * 500,
        budget="Очень длинный бюджет <&> " * 100,
        url="https://kwork.ru/projects/123",
    )
    analysis = ProjectAnalysis(
        is_programming_project=True,
        score=85,
        verdict="apply",
        priority="hot",
        short_reason="Причина <&> " * 500,
        risks=["Риск <&> " * 500 for _ in range(5)],
        application_draft="Готов выполнить задачу <&>. " * 20,
    )

    message = format_kwork_selected_project(project, analysis)

    assert len(message) <= 4096
    assert message.endswith("</blockquote>")
