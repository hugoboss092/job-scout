from html import escape
from typing import Any

import httpx

from kwork_scout.hh_models import HHStats, HHVacancy


def _money(value: int) -> str:
    return f"{value:,}".replace(",", " ")


def format_hh_salary(vacancy: HHVacancy) -> str:
    currency = "₽" if vacancy.currency == "RUR" else (vacancy.currency or "")
    if vacancy.salary_from is not None and vacancy.salary_to is not None:
        return f"{_money(vacancy.salary_from)}–{_money(vacancy.salary_to)} {currency}".strip()
    if vacancy.salary_from is not None:
        return f"от {_money(vacancy.salary_from)} {currency}".strip()
    if vacancy.salary_to is not None:
        return f"до {_money(vacancy.salary_to)} {currency}".strip()
    return "не указана"


def format_hh_vacancy(vacancy: HHVacancy) -> str:
    details = vacancy.responsibility or vacancy.requirement or "Описание откройте на HH.ru"
    return (
        "💼 <b>Новая вакансия HH.ru</b>\n\n"
        f"<b>{escape(vacancy.title)}</b>\n"
        f"🏢 {escape(vacancy.employer)} · 📍 {escape(vacancy.area)}\n"
        f"💰 <b>{escape(format_hh_salary(vacancy))}</b>\n"
        f"🕒 {escape(vacancy.schedule or 'График не указан')}\n"
        f"🧩 {escape(vacancy.experience or 'Опыт не указан')}\n\n"
        f"📝 {escape(details[:700])}"
    )


def build_hh_vacancy_keyboard(
    vacancy: HHVacancy,
    status: str = "new",
) -> dict[str, list[list[dict[str, str]]]]:
    return {
        "inline_keyboard": [
            [
                {
                    "text": "✅ Откликнулся" + (" · выбрано" if status == "applied" else ""),
                    "callback_data": f"hh:decision:applied:{vacancy.id}",
                },
                {
                    "text": "❌ Не подходит" + (" · выбрано" if status == "rejected" else ""),
                    "callback_data": f"hh:decision:rejected:{vacancy.id}",
                },
            ],
            [
                {"text": "🔗 Открыть вакансию", "url": vacancy.url},
                {"text": "💼 Раздел HH.ru", "callback_data": "source:hh"},
            ],
        ]
    }


def format_hh_dashboard(stats: HHStats, last_check: str = "ещё не выполнялась") -> str:
    conversion = (stats.applied / stats.total * 100) if stats.total else 0
    return (
        "📊 <b>HH.ru — личный кабинет</b>\n\n"
        f"📥 Всего получено: <b>{stats.total}</b>\n"
        f"🆕 Новых: <b>{stats.new}</b>\n"
        f"✅ Откликнулся: <b>{stats.applied}</b>\n"
        f"❌ Не подошли: <b>{stats.rejected}</b>\n"
        f"📈 Конверсия в отклик: <b>{conversion:.1f}%</b>\n\n"
        f"🕒 Последняя проверка: {escape(last_check)}"
    )


def build_hh_menu_keyboard(
    search_active: bool = False,
) -> dict[str, list[list[dict[str, str]]]]:
    search_button = (
        {"text": "⏹ Остановить поиск", "callback_data": "hh:scan:stop"}
        if search_active
        else {"text": "🔎 Начать поиск", "callback_data": "hh:scan:start"}
    )
    return {
        "inline_keyboard": [
            [
                {"text": "🆕 Вакансии", "callback_data": "hh:vacancies"},
                {"text": "📊 Статистика", "callback_data": "hh:stats"},
            ],
            [search_button],
            [{"text": "↩️ Все источники", "callback_data": "menu:home"}],
        ]
    }


def format_hh_menu(
    last_check: str = "ещё не выполнялась",
    search_active: bool = False,
) -> str:
    status = "🟢 Поиск включён" if search_active else "⚪ Поиск остановлен"
    return (
        "💼 <b>HH Scout</b>\n"
        "<i>Вакансии напрямую из HH.ru</i>\n\n"
        "🆕 <b>Вакансии</b> — последние предложения\n"
        "📊 <b>Статистика</b> — ваши решения\n"
        f"{status}\n\n"
        f"🕒 Последняя проверка: {escape(last_check)}"
    )


def format_hh_list(vacancies: list[HHVacancy]) -> str:
    if not vacancies:
        return "🆕 <b>Вакансии HH.ru</b>\n\nПока ничего нет. Запустите поиск."
    rows = ["🆕 <b>Последние вакансии HH.ru</b>"]
    for number, vacancy in enumerate(vacancies, start=1):
        rows.append(
            f'{number}. <a href="{escape(vacancy.url)}">{escape(vacancy.title)}</a>\n'
            f"{escape(vacancy.employer)} · {escape(format_hh_salary(vacancy))}"
        )
    return "\n\n".join(rows)


def format_hh_scan_result(stats: Any) -> str:
    return (
        "🔎 <b>Проверка HH.ru завершена</b>\n\n"
        f"Получено: <b>{stats.received}</b>\n"
        f"Не подошло по фильтру: <b>{stats.filtered}</b>\n"
        f"Отправлено новых: <b>{stats.notified}</b>\n"
        f"Уже были в базе: <b>{stats.duplicates}</b>\n"
        f"Ошибок: <b>{stats.failed}</b>"
    )


def format_hh_scan_error() -> str:
    return (
        "⚠️ <b>HH.ru временно не отдал выдачу</b>\n\n"
        "Возможна CAPTCHA или временное ограничение. Поиск HH.ru остановлен; "
        "позже его можно снова запустить кнопкой в боте."
    )


def format_hh_digest(
    vacancies: list[HHVacancy],
    limit: int = 20,
    page: int = 0,
    page_size: int = 5,
    new_count: int | None = None,
) -> str:
    selected_limit = limit if limit in {20, 30, 40} else 20
    selected = vacancies[:selected_limit]
    pages = max(1, (len(selected) + page_size - 1) // page_size)
    selected_page = min(max(page, 0), pages - 1)
    start = selected_page * page_size
    rows = [f"🔥 <b>Топ-{selected_limit} вакансий HH.ru</b>"]
    if new_count is not None:
        rows.append(f"Новых в этой проверке: <b>{new_count}</b>")
    rows.append(f"Страница <b>{selected_page + 1}/{pages}</b>")
    if not selected:
        rows.append("\nПодходящих вакансий пока нет.")
        return "\n".join(rows)
    for index, vacancy in enumerate(
        selected[start : start + page_size],
        start=start + 1,
    ):
        rows.append(
            f'\n<b>{index}.</b> <a href="{escape(vacancy.url)}">'
            f"{escape(vacancy.title)}</a>\n"
            f"🏢 {escape(vacancy.employer)} · 💰 {escape(format_hh_salary(vacancy))}\n"
            f"📍 {escape(vacancy.area)} · {escape(vacancy.experience or 'Опыт не указан')}"
        )
    return "\n".join(rows)


def build_hh_digest_keyboard(
    total: int,
    limit: int = 20,
    page: int = 0,
    page_size: int = 5,
) -> dict[str, list[list[dict[str, str]]]]:
    selected_limit = limit if limit in {20, 30, 40} else 20
    visible_total = min(total, selected_limit)
    pages = max(1, (visible_total + page_size - 1) // page_size)
    selected_page = min(max(page, 0), pages - 1)
    size_row = [
        {
            "text": ("✅ " if size == selected_limit else "") + f"Топ-{size}",
            "callback_data": f"hh:digest:{size}:0",
        }
        for size in (20, 30, 40)
    ]
    navigation: list[dict[str, str]] = []
    if selected_page > 0:
        navigation.append(
            {
                "text": "◀️",
                "callback_data": f"hh:digest:{selected_limit}:{selected_page - 1}",
            }
        )
    navigation.append(
        {
            "text": f"{selected_page + 1}/{pages}",
            "callback_data": "hh:digest:noop",
        }
    )
    if selected_page + 1 < pages:
        navigation.append(
            {
                "text": "▶️",
                "callback_data": f"hh:digest:{selected_limit}:{selected_page + 1}",
            }
        )
    return {
        "inline_keyboard": [
            size_row,
            navigation,
            [{"text": "💼 Раздел HH.ru", "callback_data": "source:hh"}],
        ]
    }


def format_hh_new_summary(count: int) -> str:
    remainder_100 = count % 100
    remainder_10 = count % 10
    if 11 <= remainder_100 <= 14:
        wording = "новых вакансий"
    elif remainder_10 == 1:
        wording = "новая вакансия"
    elif 2 <= remainder_10 <= 4:
        wording = "новые вакансии"
    else:
        wording = "новых вакансий"
    return (
        f"🆕 <b>{count} {wording}</b>\n\n"
        "Подходят по вашему профилю и требуют меньше трёх лет опыта.\n"
        "Нажмите кнопку, чтобы посмотреть список."
    )


def build_hh_new_summary_keyboard(
    batch_id: int,
    count: int,
) -> dict[str, list[list[dict[str, str]]]]:
    return {
        "inline_keyboard": [
            [
                {
                    "text": f"👀 Посмотреть ({count})",
                    "callback_data": f"hh:batch:{batch_id}:0",
                }
            ],
            [{"text": "💼 Раздел HH.ru", "callback_data": "source:hh"}],
        ]
    }


def format_hh_batch(
    vacancies: list[HHVacancy],
    batch_id: int,
    page: int = 0,
    page_size: int = 5,
) -> str:
    pages = max(1, (len(vacancies) + page_size - 1) // page_size)
    selected_page = min(max(page, 0), pages - 1)
    start = selected_page * page_size
    rows = [
        f"🆕 <b>Новые вакансии — {len(vacancies)}</b>",
        f"Страница <b>{selected_page + 1}/{pages}</b>",
    ]
    if not vacancies:
        rows.append("\nВ этой подборке вакансий нет.")
        return "\n".join(rows)
    for index, vacancy in enumerate(
        vacancies[start : start + page_size],
        start=start + 1,
    ):
        rows.append(
            f'\n<b>{index}.</b> <a href="{escape(vacancy.url)}">'
            f"{escape(vacancy.title)}</a>\n"
            f"🏢 {escape(vacancy.employer)} · 💰 {escape(format_hh_salary(vacancy))}\n"
            f"📍 {escape(vacancy.area)} · {escape(vacancy.experience or 'Опыт не указан')}"
        )
    return "\n".join(rows)


def build_hh_batch_keyboard(
    batch_id: int,
    total: int,
    page: int = 0,
    page_size: int = 5,
) -> dict[str, list[list[dict[str, str]]]]:
    pages = max(1, (total + page_size - 1) // page_size)
    selected_page = min(max(page, 0), pages - 1)
    navigation: list[dict[str, str]] = []
    if selected_page > 0:
        navigation.append(
            {
                "text": "◀️",
                "callback_data": f"hh:batch:{batch_id}:{selected_page - 1}",
            }
        )
    navigation.append(
        {
            "text": f"{selected_page + 1}/{pages}",
            "callback_data": "hh:batch:noop",
        }
    )
    if selected_page + 1 < pages:
        navigation.append(
            {
                "text": "▶️",
                "callback_data": f"hh:batch:{batch_id}:{selected_page + 1}",
            }
        )
    return {
        "inline_keyboard": [
            navigation,
            [{"text": "💼 Раздел HH.ru", "callback_data": "source:hh"}],
        ]
    }


class HHTelegramNotifier:
    def __init__(self, token: str, chat_id: str, client: Any | None = None) -> None:
        self.base_url = f"https://api.telegram.org/bot{token}"
        self.chat_id = str(chat_id)
        self.client = client or httpx.Client(timeout=20)

    def send(self, vacancy: HHVacancy) -> None:
        response = self.client.post(
            f"{self.base_url}/sendMessage",
            json={
                "chat_id": self.chat_id,
                "text": format_hh_vacancy(vacancy),
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
                "reply_markup": build_hh_vacancy_keyboard(vacancy),
            },
        )
        response.raise_for_status()

    def send_digest(self, vacancies: list[HHVacancy], new_count: int) -> None:
        response = self.client.post(
            f"{self.base_url}/sendMessage",
            json={
                "chat_id": self.chat_id,
                "text": format_hh_digest(vacancies, new_count=new_count),
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
                "reply_markup": build_hh_digest_keyboard(
                    total=len(vacancies),
                    limit=20,
                    page=0,
                ),
            },
        )
        response.raise_for_status()

    def send_new_vacancies(self, batch_id: int, count: int) -> None:
        response = self.client.post(
            f"{self.base_url}/sendMessage",
            json={
                "chat_id": self.chat_id,
                "text": format_hh_new_summary(count),
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
                "reply_markup": build_hh_new_summary_keyboard(batch_id, count),
            },
        )
        response.raise_for_status()
