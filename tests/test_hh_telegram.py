from kwork_scout.hh_models import HHStats
from kwork_scout.hh_telegram import (
    HHTelegramNotifier,
    build_hh_batch_keyboard,
    build_hh_new_summary_keyboard,
    build_hh_digest_keyboard,
    build_hh_vacancy_keyboard,
    format_hh_digest,
    format_hh_dashboard,
    format_hh_batch,
    format_hh_new_summary,
    format_hh_vacancy,
)

from test_hh_storage import sample_hh_vacancy


def test_formats_hh_vacancy_card_and_actions() -> None:
    vacancy = sample_hh_vacancy()

    text = format_hh_vacancy(vacancy)
    keyboard = build_hh_vacancy_keyboard(vacancy)["inline_keyboard"]

    assert text.startswith("💼 <b>Новая вакансия HH.ru</b>")
    assert "Python-разработчик" in text
    assert "180 000–240 000 ₽" in text
    assert keyboard[0][0]["callback_data"] == "hh:decision:applied:123"
    assert keyboard[0][1]["callback_data"] == "hh:decision:rejected:123"
    assert keyboard[1][0]["url"] == vacancy.url


def test_formats_hh_dashboard() -> None:
    text = format_hh_dashboard(
        HHStats(total=12, new=7, applied=3, rejected=2),
        last_check="14:20",
    )

    assert text.startswith("📊 <b>HH.ru — личный кабинет</b>")
    assert "Новых: <b>7</b>" in text
    assert "Откликнулся: <b>3</b>" in text
    assert "Последняя проверка: 14:20" in text


def test_formats_paginated_hh_digest_with_top_size_buttons() -> None:
    vacancies = [sample_hh_vacancy(str(number)) for number in range(1, 8)]

    text = format_hh_digest(vacancies, limit=20, page=1, page_size=5, new_count=7)
    keyboard = build_hh_digest_keyboard(
        total=len(vacancies), limit=20, page=1, page_size=5
    )["inline_keyboard"]

    assert text.startswith("🔥 <b>Топ-20 вакансий HH.ru</b>")
    assert "Новых в этой проверке: <b>7</b>" in text
    assert "6." in text
    assert "7." in text
    assert "1." not in text
    assert [button["callback_data"] for button in keyboard[0]] == [
        "hh:digest:20:0",
        "hh:digest:30:0",
        "hh:digest:40:0",
    ]
    assert keyboard[1][0]["callback_data"] == "hh:digest:20:0"


def test_notifier_sends_one_message_for_whole_digest() -> None:
    class FakeResponse:
        def raise_for_status(self):
            pass

    class FakeClient:
        def __init__(self):
            self.calls = []

        def post(self, url, json):
            self.calls.append((url, json))
            return FakeResponse()

    client = FakeClient()
    notifier = HHTelegramNotifier("token", "42", client=client)

    notifier.send_new_vacancies(batch_id=17, count=23)

    assert len(client.calls) == 1
    url, payload = client.calls[0]
    assert url.endswith("/sendMessage")
    assert "23 новые вакансии" in payload["text"]
    assert "Python-разработчик" not in payload["text"]
    assert payload["reply_markup"]["inline_keyboard"][0][0]["callback_data"] == "hh:batch:17:0"


def test_formats_new_vacancy_summary_and_exact_batch_page() -> None:
    vacancies = [sample_hh_vacancy(str(number)) for number in range(1, 8)]

    summary = format_hh_new_summary(23)
    summary_keyboard = build_hh_new_summary_keyboard(batch_id=9, count=23)
    page = format_hh_batch(vacancies, batch_id=9, page=1, page_size=5)
    page_keyboard = build_hh_batch_keyboard(
        batch_id=9,
        total=len(vacancies),
        page=1,
        page_size=5,
    )["inline_keyboard"]

    assert summary.startswith("🆕 <b>23 новые вакансии</b>")
    assert summary_keyboard["inline_keyboard"][0][0]["callback_data"] == "hh:batch:9:0"
    assert page.startswith("🆕 <b>Новые вакансии — 7</b>")
    assert "6." in page
    assert "7." in page
    assert "1." not in page
    assert page_keyboard[0][0]["callback_data"] == "hh:batch:9:0"
