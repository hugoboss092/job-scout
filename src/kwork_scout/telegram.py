from html import escape
from typing import Any

import httpx

from kwork_scout.models import ProjectAnalysis, ProjectCandidate
from kwork_scout.storage import DailyStats


_PRIORITY_ICON = {"hot": "🔥", "normal": "🟢", "low": "⚪"}
_VERDICT_LABEL = {"apply": "Откликаться", "clarify": "Уточнить", "skip": "Пропустить"}


def build_source_menu_keyboard() -> dict[str, list[list[dict[str, str]]]]:
    return {
        "inline_keyboard": [[
            {"text": "🎯 Kwork", "callback_data": "source:kwork"},
            {"text": "💼 HH.ru", "callback_data": "source:hh"},
        ]]
    }


def format_source_menu() -> str:
    return (
        "🧭 <b>Job Scout</b>\n"
        "<i>Два рынка — один пульт</i>\n\n"
        "🎯 <b>Kwork</b> — проекты и разовые задачи\n"
        "💼 <b>HH.ru</b> — вакансии и постоянная работа\n\n"
        "Выберите раздел:"
    )


def build_main_menu_keyboard(
    search_active: bool = False,
) -> dict[str, list[list[dict[str, str]]]]:
    search_button = (
        {"text": "⏹ Остановить поиск", "callback_data": "scan:stop"}
        if search_active
        else {"text": "🔎 Начать поиск", "callback_data": "scan:start"}
    )
    return {
        "inline_keyboard": [
            [
                {"text": "📁 Проекты", "callback_data": "menu:projects"},
                {"text": "📊 ЛК", "callback_data": "menu:dashboard"},
            ],
            [search_button],
            [{"text": "↩️ Все источники", "callback_data": "menu:home"}],
        ]
    }


def format_main_menu(
    last_check: str = "ещё не выполнялась",
    search_active: bool = False,
) -> str:
    status = "🟢 Поиск включён" if search_active else "⚪ Поиск остановлен"
    return (
        "🧭 <b>Kwork Scout</b>\n"
        "<i>Ваш пульт поиска проектов</i>\n\n"
        "📁 <b>Проекты</b> — последние подходящие задачи\n"
        "📊 <b>ЛК</b> — результаты за сегодня\n"
        f"{status}\n\n"
        f"🕒 Последняя проверка: {escape(last_check)}"
    )


def format_project_list(projects: list[ProjectCandidate]) -> str:
    if not projects:
        return (
            "📁 <b>Проекты</b>\n\n"
            "Подходящих проектов пока нет. Нажмите «Начать поиск», чтобы просмотреть Kwork."
        )
    rows = ["📁 <b>Последние подходящие проекты</b>"]
    for number, project in enumerate(projects, start=1):
        budget = escape(project.budget or "бюджет не указан")
        rows.append(
            f'{number}. <a href="{escape(project.url)}">{escape(project.title)}</a> — {budget}'
        )
    return "\n\n".join(rows)


def format_kwork_new_summary(count: int) -> str:
    remainder_100 = count % 100
    remainder_10 = count % 10
    if 11 <= remainder_100 <= 14:
        wording = "новых проектов Kwork"
    elif remainder_10 == 1:
        wording = "новый проект Kwork"
    elif 2 <= remainder_10 <= 4:
        wording = "новых проекта Kwork"
    else:
        wording = "новых проектов Kwork"
    return (
        f"🆕 <b>{count} {wording}</b>\n\n"
        "Проекты подходят по вашему профилю и ещё не отправлялись ранее.\n"
        "Нажмите кнопку, чтобы посмотреть подборку."
    )


def build_kwork_new_summary_keyboard(
    batch_id: int,
    count: int,
) -> dict[str, list[list[dict[str, str]]]]:
    return {
        "inline_keyboard": [
            [
                {
                    "text": f"👀 Посмотреть ({count})",
                    "callback_data": f"kwork:batch:{batch_id}:0",
                }
            ],
            [{"text": "🎯 Раздел Kwork", "callback_data": "source:kwork"}],
        ]
    }


def format_kwork_batch(
    projects: list[ProjectCandidate],
    batch_id: int,
    page: int = 0,
    page_size: int = 5,
) -> str:
    pages = max(1, (len(projects) + page_size - 1) // page_size)
    selected_page = min(max(page, 0), pages - 1)
    start = selected_page * page_size
    rows = [
        f"🆕 <b>Новые проекты Kwork — {len(projects)}</b>",
        f"Страница <b>{selected_page + 1}/{pages}</b>",
    ]
    if not projects:
        rows.append("\nВ этой подборке проектов нет.")
        return "\n".join(rows)
    for index, project in enumerate(
        projects[start : start + page_size],
        start=start + 1,
    ):
        rows.append(
            f'\n<b>{index}.</b> <a href="{escape(project.url)}">'
            f"{escape(project.title)}</a>\n"
            f"💰 {escape(project.budget or 'бюджет не указан')}\n"
            f"📝 {escape(_clip(project.description, 280))}"
        )
    return "\n".join(rows)


def build_kwork_batch_keyboard(
    batch_id: int,
    total: int,
    page: int = 0,
    page_size: int = 5,
    project_source_ids: list[str] | None = None,
) -> dict[str, list[list[dict[str, str]]]]:
    pages = max(1, (total + page_size - 1) // page_size)
    selected_page = min(max(page, 0), pages - 1)
    navigation: list[dict[str, str]] = []
    if selected_page > 0:
        navigation.append(
            {
                "text": "◀️",
                "callback_data": f"kwork:batch:{batch_id}:{selected_page - 1}",
            }
        )
    navigation.append(
        {
            "text": f"{selected_page + 1}/{pages}",
            "callback_data": "kwork:batch:noop",
        }
    )
    if selected_page + 1 < pages:
        navigation.append(
            {
                "text": "▶️",
                "callback_data": f"kwork:batch:{batch_id}:{selected_page + 1}",
            }
        )
    project_rows: list[list[dict[str, str]]] = []
    if project_source_ids:
        start = selected_page * page_size
        buttons = [
            {
                "text": f"✉️ Отклик {number}",
                "callback_data": (
                    f"kwork:project:{source_id}:{batch_id}:{selected_page}"
                ),
            }
            for number, source_id in enumerate(
                project_source_ids[start : start + page_size],
                start=start + 1,
            )
        ]
        project_rows = [buttons[index : index + 2] for index in range(0, len(buttons), 2)]
    return {
        "inline_keyboard": project_rows
        + [
            navigation,
            [{"text": "🎯 Раздел Kwork", "callback_data": "source:kwork"}],
        ]
    }


def format_scan_result(stats: Any) -> str:
    if hasattr(stats, "received"):
        return (
            "🔎 <b>Проверка Kwork завершена</b>\n\n"
            f"Просмотрено объявлений: <b>{stats.received}</b>\n"
            f"Новых подходящих: <b>{stats.notified}</b>\n"
            f"Отсеяно фильтром: <b>{stats.filtered}</b>\n"
            f"Уже были в базе: <b>{stats.duplicates}</b>\n"
            f"Ошибок: <b>{stats.failed}</b>"
        )
    return (
        "🔎 <b>Проверка завершена</b>\n\n"
        f"Писем проверено: <b>{stats.emails}</b>\n"
        f"Найдено проектов: <b>{stats.projects}</b>\n"
        f"Отправлено подходящих: <b>{stats.notified}</b>\n"
        f"Отсеяно фильтром: <b>{stats.skipped}</b>\n"
        f"Уже были в базе: <b>{stats.duplicates}</b>\n"
        f"Ошибок: <b>{stats.failed}</b>"
    )


def format_scan_error() -> str:
    return (
        "⚠️ <b>Kwork временно не отдал список проектов</b>\n\n"
        "Возможна CAPTCHA или временное ограничение сайта. Поиск остановлен; "
        "его можно запустить позже кнопкой в боте."
    )


def _list_block(title: str, items: list[str]) -> str:
    if not items:
        return ""
    rendered = "\n".join(
        f"• {_escape_clip(item, 180, 220)}" for item in items[:3]
    )
    return f"\n\n<b>{title}</b>\n{rendered}"


def _clip(text: str, limit: int) -> str:
    normalized = " ".join(text.split())
    if len(normalized) <= limit:
        return normalized
    return normalized[: limit - 1].rstrip() + "…"


def _escape_clip(text: str, max_chars: int, max_escaped_chars: int) -> str:
    normalized = " ".join(text.split())
    raw = normalized[:max_chars]
    truncated = len(raw) < len(normalized)
    escaped_parts: list[str] = []
    escaped_length = 0
    content_limit = max(0, max_escaped_chars - 1)
    for character in raw:
        escaped_character = escape(character)
        if escaped_length + len(escaped_character) > content_limit:
            truncated = True
            break
        escaped_parts.append(escaped_character)
        escaped_length += len(escaped_character)
    if truncated:
        escaped_parts.append("…")
    return "".join(escaped_parts)


def build_inline_keyboard(
    project: ProjectCandidate,
    analysis: ProjectAnalysis,
    decision: str = "pending",
) -> dict[str, list[list[dict[str, object]]]]:
    details = analysis.short_reason
    if analysis.risks:
        details += " Риски: " + "; ".join(analysis.risks)
    return {
        "inline_keyboard": [
            [
                {
                    "text": "📄 Текст",
                    "copy_text": {"text": _clip(project.description, 256)},
                },
                {
                    "text": "💡 Детали",
                    "copy_text": {"text": _clip(details, 256)},
                },
                {
                    "text": "✉️ Письмо",
                    "copy_text": {"text": _clip(analysis.application_draft, 256)},
                },
            ],
            [
                {
                    "text": "✅ Откликнулся" + (" · выбрано" if decision == "responded" else ""),
                    "callback_data": f"decision:responded:{project.source_id}",
                },
                {
                    "text": "❌ Отклонить" + (" · выбрано" if decision == "rejected" else ""),
                    "callback_data": f"decision:rejected:{project.source_id}",
                },
            ],
            [
                {"text": "📊 Личный кабинет", "callback_data": "stats"},
                {"text": "🔗 Открыть заказ", "url": project.url},
            ],
        ]
    }


def format_dashboard(stats: DailyStats, last_check: str = "ещё не выполнялась") -> str:
    conversion = (stats.responded / stats.suitable * 100) if stats.suitable else 0
    average = f"{stats.average_score:.1f}" if stats.average_score is not None else "—"
    if stats.pending:
        focus = f"Сегодня осталось разобрать {stats.pending} проект(а/ов)."
    elif stats.suitable:
        focus = "Все подходящие проекты за сегодня разобраны."
    else:
        focus = "Подходящих проектов сегодня пока нет."
    return (
        "📊 <b>Личный кабинет Kwork Scout</b>\n"
        "📅 <i>Статистика за сегодня</i>\n\n"
        f"📥 Получено: <b>{stats.received}</b>\n"
        f"🎯 Прошло фильтр: <b>{stats.suitable}</b>\n"
        f"🚫 Автофильтр: <b>{stats.auto_skipped}</b>\n\n"
        f"✅ Откликнулся: <b>{stats.responded}</b>\n"
        f"❌ Отклонено: <b>{stats.rejected}</b>\n"
        f"⏳ Ожидают решения: <b>{stats.pending}</b>\n\n"
        f"🔥 Горячих: <b>{stats.hot}</b>\n"
        f"⭐ Средняя оценка: <b>{average}</b>\n"
        f"📈 Конверсия в отклик: <b>{conversion:.1f}%</b>\n\n"
        f"🧭 <b>Фокус:</b> {focus}\n"
        f"🕒 Последняя проверка: {escape(last_check)}"
    )


def format_telegram_message(
    project: ProjectCandidate, analysis: ProjectAnalysis
) -> str:
    icon = _PRIORITY_ICON[analysis.priority]
    description = project.description
    if description.casefold() == project.title.casefold() and analysis.summary:
        description = analysis.summary
    budget = project.budget or "не указан"
    parts = [
        "🎯 <b>Новая задача Kwork</b>",
        f"\n\n{icon} <b>оценка {analysis.score}/100</b> · {_VERDICT_LABEL[analysis.verdict]}",
        f"\n<b>{_escape_clip(project.title, 240, 300)}</b> — "
        f"{_escape_clip(budget, 120, 160)}",
        "\n\n📍 <i>Источник: Kwork</i>",
        f"\n💰 <i>Бюджет: {_escape_clip(budget, 120, 160)}</i>",
        f"\n📝 <b>Описание:</b> {_escape_clip(description, 900, 1050)}",
    ]
    if analysis.short_reason:
        parts.append(
            "\n\n💡 <b>Почему подходит:</b> "
            + _escape_clip(analysis.short_reason, 500, 550)
        )
    if analysis.risks:
        parts.append(_list_block("Риски", analysis.risks))
    if analysis.application_draft:
        parts.append("\n\n✉️ <i>Черновик отклика готов — нажмите кнопку</i>")
    return "".join(parts)


def format_kwork_selected_project(
    project: ProjectCandidate,
    analysis: ProjectAnalysis,
) -> str:
    message = format_telegram_message(project, analysis)
    draft = _clip(
        analysis.application_draft or "Отклик пока не сформирован.",
        256,
    )
    return (
        message
        + "\n\n✉️ <b>Готовый отклик</b>\n<blockquote>"
        + _escape_clip(draft, 256, 300)
        + "</blockquote>"
    )


def build_kwork_selected_project_keyboard(
    project: ProjectCandidate,
    analysis: ProjectAnalysis,
    batch_id: int,
    page: int,
    decision: str = "pending",
) -> dict[str, list[list[dict[str, object]]]]:
    return {
        "inline_keyboard": [
            [
                {
                    "text": "📋 Скопировать отклик",
                    "copy_text": {"text": _clip(analysis.application_draft, 256)},
                }
            ],
            [
                {
                    "text": "✅ Откликнулся"
                    + (" · выбрано" if decision == "responded" else ""),
                    "callback_data": (
                        f"kwork:decision:responded:{project.source_id}:{batch_id}:{page}"
                    ),
                },
                {
                    "text": "❌ Отклонить"
                    + (" · выбрано" if decision == "rejected" else ""),
                    "callback_data": (
                        f"kwork:decision:rejected:{project.source_id}:{batch_id}:{page}"
                    ),
                },
            ],
            [
                {"text": "🔗 Открыть заказ", "url": project.url},
                {
                    "text": "↩️ К подборке",
                    "callback_data": f"kwork:batch:{batch_id}:{page}",
                },
            ],
        ]
    }


class TelegramNotifier:
    def __init__(self, token: str, chat_id: str, client: Any | None = None) -> None:
        self.token = token
        self.chat_id = chat_id
        self.client = client or httpx.Client(timeout=20)

    def send(self, project: ProjectCandidate, analysis: ProjectAnalysis) -> None:
        response = self.client.post(
            f"https://api.telegram.org/bot{self.token}/sendMessage",
            json={
                "chat_id": self.chat_id,
                "text": format_telegram_message(project, analysis),
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
                "reply_markup": build_inline_keyboard(project, analysis),
            },
        )
        response.raise_for_status()

    def send_new_projects(self, batch_id: int, count: int) -> None:
        response = self.client.post(
            f"https://api.telegram.org/bot{self.token}/sendMessage",
            json={
                "chat_id": self.chat_id,
                "text": format_kwork_new_summary(count),
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
                "reply_markup": build_kwork_new_summary_keyboard(batch_id, count),
            },
        )
        response.raise_for_status()
