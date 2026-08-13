from datetime import datetime

import httpx

from kwork_scout.models import ProjectAnalysis, ProjectCandidate
from kwork_scout.storage import ProjectRepository
from kwork_scout.telegram_controller import TelegramController
from kwork_scout.hh_storage import HHVacancyRepository

from test_hh_storage import sample_hh_vacancy


class FakeResponse:
    def __init__(self, payload=None) -> None:
        self.payload = payload or {"ok": True, "result": True}

    def raise_for_status(self) -> None:
        pass

    def json(self):
        return self.payload


class FakeClient:
    def __init__(self, updates) -> None:
        self.updates = updates
        self.calls = []

    def post(self, url, json):
        self.calls.append((url, json))
        if url.endswith("/getUpdates"):
            return FakeResponse({"ok": True, "result": self.updates})
        return FakeResponse()


def test_expired_callback_does_not_stop_later_telegram_commands(tmp_path) -> None:
    repository = ProjectRepository(tmp_path / "scout.db")
    repository.initialize()

    class ClientWithExpiredCallback(FakeClient):
        def post(self, url, json):
            self.calls.append((url, json))
            if url.endswith("/getUpdates"):
                return FakeResponse({"ok": True, "result": self.updates})
            if url.endswith("/answerCallbackQuery"):
                request = httpx.Request("POST", url)
                return httpx.Response(400, request=request)
            return FakeResponse()

    client = ClientWithExpiredCallback(
        [
            {
                "update_id": 200,
                "callback_query": {
                    "id": "expired-callback",
                    "message": {"message_id": 100, "chat": {"id": 42}},
                    "data": "source:kwork",
                },
            },
            {
                "update_id": 201,
                "message": {
                    "message_id": 101,
                    "chat": {"id": 42},
                    "text": "/start",
                },
            },
        ]
    )

    result = TelegramController("secret", "42", repository, client).process_updates()

    assert result.processed == 2
    assert repository.get_meta("telegram_offset") == "202"
    assert any(url.endswith("/sendMessage") for url, _ in client.calls)


def saved_project(repository: ProjectRepository) -> ProjectCandidate:
    project = ProjectCandidate(
        source_id="123",
        title="Telegram-бот",
        description="Нужен бот",
        budget="15 000 ₽",
        url="https://kwork.ru/projects/123/view",
    )
    analysis = ProjectAnalysis(
        is_programming_project=True,
        score=85,
        verdict="apply",
        priority="hot",
        application_draft="Готов обсудить задачу.",
    )
    repository.add_project(project)
    repository.set_status(project.source_id, "notified", analysis.model_dump_json())
    return project


def test_records_responded_button_and_updates_keyboard(tmp_path) -> None:
    repository = ProjectRepository(tmp_path / "scout.db")
    repository.initialize()
    project = saved_project(repository)
    client = FakeClient(
        [
            {
                "update_id": 100,
                "callback_query": {
                    "id": "callback-1",
                    "from": {"id": 42},
                    "message": {"message_id": 77, "chat": {"id": 42}},
                    "data": f"decision:responded:{project.source_id}",
                },
            }
        ]
    )

    result = TelegramController("secret", "42", repository, client).process_updates()

    assert result.processed == 1
    assert repository.get_project(project.source_id).decision == "responded"
    assert any(url.endswith("/answerCallbackQuery") for url, _ in client.calls)
    edit = next(payload for url, payload in client.calls if url.endswith("/editMessageReplyMarkup"))
    assert "выбрано" in edit["reply_markup"]["inline_keyboard"][1][0]["text"]


def test_stats_command_sends_daily_dashboard(tmp_path) -> None:
    now = datetime(2026, 7, 23, 12, 0)
    repository = ProjectRepository(tmp_path / "scout.db", now_provider=lambda: now)
    repository.initialize()
    saved_project(repository)
    repository.set_meta("last_scan", "11:58")
    client = FakeClient(
        [
            {
                "update_id": 101,
                "message": {
                    "message_id": 78,
                    "chat": {"id": 42},
                    "text": "/stats",
                },
            }
        ]
    )

    TelegramController("secret", "42", repository, client).process_updates()

    sent = next(payload for url, payload in client.calls if url.endswith("/sendMessage"))
    assert "Личный кабинет Kwork Scout" in sent["text"]
    assert "📥 Получено: <b>1</b>" in sent["text"]
    assert "🕒 Последняя проверка: 11:58" in sent["text"]


def test_start_command_opens_main_menu(tmp_path) -> None:
    repository = ProjectRepository(tmp_path / "scout.db")
    repository.initialize()
    repository.set_meta("last_scan", "12:15")
    client = FakeClient(
        [
            {
                "update_id": 102,
                "message": {
                    "message_id": 79,
                    "chat": {"id": 42},
                    "text": "/start",
                },
            }
        ]
    )

    result = TelegramController("secret", "42", repository, client).process_updates()

    assert result.processed == 1
    assert result.scan_requested is False
    sent = next(payload for url, payload in client.calls if url.endswith("/sendMessage"))
    assert sent["text"].startswith("🧭 <b>Job Scout</b>")
    assert sent["reply_markup"]["inline_keyboard"][0][0]["callback_data"] == "source:kwork"
    assert sent["reply_markup"]["inline_keyboard"][0][1]["callback_data"] == "source:hh"


def test_source_buttons_open_kwork_and_hh_sections_in_same_message(tmp_path) -> None:
    repository = ProjectRepository(tmp_path / "scout.db")
    repository.initialize()
    hh_repository = HHVacancyRepository(tmp_path / "scout.db")
    hh_repository.initialize()
    client = FakeClient(
        [
            {
                "update_id": 107,
                "callback_query": {
                    "id": "callback-hh",
                    "from": {"id": 42},
                    "message": {"message_id": 84, "chat": {"id": 42}},
                    "data": "source:hh",
                },
            }
        ]
    )

    TelegramController(
        "secret", "42", repository, client, hh_repository=hh_repository
    ).process_updates()

    edit = next(payload for url, payload in client.calls if url.endswith("/editMessageText"))
    assert edit["message_id"] == 84
    assert edit["text"].startswith("💼 <b>HH Scout</b>")
    callbacks = [
        button.get("callback_data")
        for row in edit["reply_markup"]["inline_keyboard"]
        for button in row
    ]
    assert "hh:scan:start" in callbacks
    assert "menu:home" in callbacks


def test_search_button_requests_mail_scan(tmp_path) -> None:
    repository = ProjectRepository(tmp_path / "scout.db")
    repository.initialize()
    client = FakeClient(
        [
            {
                "update_id": 103,
                "callback_query": {
                    "id": "callback-search",
                    "from": {"id": 42},
                    "message": {"message_id": 80, "chat": {"id": 42}},
                    "data": "scan:start",
                },
            }
        ]
    )

    result = TelegramController("secret", "42", repository, client).process_updates()

    assert result.processed == 1
    assert result.scan_requested is True
    assert result.scan_message_id == 80
    assert repository.get_meta("search_active") == "1"
    assert not any(url.endswith("/sendMessage") for url, _ in client.calls)
    edit = next(payload for url, payload in client.calls if url.endswith("/editMessageText"))
    assert edit["message_id"] == 80
    assert "Поиск включён" in edit["text"]
    answer = next(payload for url, payload in client.calls if url.endswith("/answerCallbackQuery"))
    assert "Проверяю" in answer["text"]


def test_stop_button_disables_future_mail_scans(tmp_path) -> None:
    repository = ProjectRepository(tmp_path / "scout.db")
    repository.initialize()
    repository.set_meta("search_active", "1")
    client = FakeClient(
        [
            {
                "update_id": 105,
                "callback_query": {
                    "id": "callback-stop",
                    "from": {"id": 42},
                    "message": {"message_id": 82, "chat": {"id": 42}},
                    "data": "scan:stop",
                },
            }
        ]
    )

    result = TelegramController("secret", "42", repository, client).process_updates()

    assert result.processed == 1
    assert result.scan_requested is False
    assert repository.get_meta("search_active") == "0"
    answer = next(payload for url, payload in client.calls if url.endswith("/answerCallbackQuery"))
    assert "остановлен" in answer["text"]
    edit = next(payload for url, payload in client.calls if url.endswith("/editMessageText"))
    assert edit["message_id"] == 82
    assert "Поиск остановлен" in edit["text"]
    assert edit["reply_markup"]["inline_keyboard"][1][0]["callback_data"] == "scan:start"


def test_projects_section_edits_main_menu_message(tmp_path) -> None:
    repository = ProjectRepository(tmp_path / "scout.db")
    repository.initialize()
    saved_project(repository)
    client = FakeClient(
        [
            {
                "update_id": 104,
                "callback_query": {
                    "id": "callback-projects",
                    "from": {"id": 42},
                    "message": {"message_id": 81, "chat": {"id": 42}},
                    "data": "menu:projects",
                },
            }
        ]
    )

    result = TelegramController("secret", "42", repository, client).process_updates()

    assert result.processed == 1
    assert not any(url.endswith("/sendMessage") for url, _ in client.calls)
    edit = next(payload for url, payload in client.calls if url.endswith("/editMessageText"))
    assert edit["message_id"] == 81
    assert "Последние подходящие проекты" in edit["text"]
    assert "Telegram-бот" in edit["text"]


def test_dashboard_button_edits_main_menu_message(tmp_path) -> None:
    repository = ProjectRepository(tmp_path / "scout.db")
    repository.initialize()
    client = FakeClient(
        [
            {
                "update_id": 106,
                "callback_query": {
                    "id": "callback-dashboard",
                    "from": {"id": 42},
                    "message": {"message_id": 83, "chat": {"id": 42}},
                    "data": "menu:dashboard",
                },
            }
        ]
    )

    TelegramController("secret", "42", repository, client).process_updates()

    assert not any(url.endswith("/sendMessage") for url, _ in client.calls)
    edit = next(payload for url, payload in client.calls if url.endswith("/editMessageText"))
    assert edit["message_id"] == 83
    assert "Личный кабинет Kwork Scout" in edit["text"]


def test_hh_search_button_requests_hh_scan(tmp_path) -> None:
    repository = ProjectRepository(tmp_path / "scout.db")
    repository.initialize()
    hh_repository = HHVacancyRepository(tmp_path / "scout.db")
    hh_repository.initialize()
    client = FakeClient(
        [
            {
                "update_id": 108,
                "callback_query": {
                    "id": "callback-hh-search",
                    "from": {"id": 42},
                    "message": {"message_id": 85, "chat": {"id": 42}},
                    "data": "hh:scan:start",
                },
            }
        ]
    )

    result = TelegramController(
        "secret", "42", repository, client, hh_repository=hh_repository
    ).process_updates()

    assert result.hh_scan_requested is True
    assert result.hh_scan_message_id == 85
    assert repository.get_meta("hh_search_active") == "1"


def test_hh_decision_updates_vacancy_and_keyboard(tmp_path) -> None:
    repository = ProjectRepository(tmp_path / "scout.db")
    repository.initialize()
    hh_repository = HHVacancyRepository(tmp_path / "scout.db")
    hh_repository.initialize()
    vacancy = sample_hh_vacancy()
    hh_repository.add(vacancy)
    client = FakeClient(
        [
            {
                "update_id": 109,
                "callback_query": {
                    "id": "callback-hh-applied",
                    "from": {"id": 42},
                    "message": {"message_id": 86, "chat": {"id": 42}},
                    "data": "hh:decision:applied:123",
                },
            }
        ]
    )

    TelegramController(
        "secret", "42", repository, client, hh_repository=hh_repository
    ).process_updates()

    assert hh_repository.get("123").status == "applied"
    edit = next(payload for url, payload in client.calls if url.endswith("/editMessageReplyMarkup"))
    assert "выбрано" in edit["reply_markup"]["inline_keyboard"][0][0]["text"]


def test_hh_digest_buttons_change_same_message_and_top_size(tmp_path) -> None:
    repository = ProjectRepository(tmp_path / "scout.db")
    repository.initialize()
    hh_repository = HHVacancyRepository(tmp_path / "scout.db")
    hh_repository.initialize()
    for number in range(1, 8):
        hh_repository.add(sample_hh_vacancy(str(number)))
    client = FakeClient(
        [
            {
                "update_id": 110,
                "callback_query": {
                    "id": "callback-hh-digest",
                    "from": {"id": 42},
                    "message": {"message_id": 87, "chat": {"id": 42}},
                    "data": "hh:digest:40:1",
                },
            }
        ]
    )

    TelegramController(
        "secret", "42", repository, client, hh_repository=hh_repository
    ).process_updates()

    assert not any(url.endswith("/sendMessage") for url, _ in client.calls)
    edit = next(payload for url, payload in client.calls if url.endswith("/editMessageText"))
    assert edit["message_id"] == 87
    assert edit["text"].startswith("🔥 <b>Топ-40 вакансий HH.ru</b>")
    assert "6." in edit["text"]


def test_hh_digest_button_hides_stored_vacancies_requiring_three_years(tmp_path) -> None:
    repository = ProjectRepository(tmp_path / "scout.db")
    repository.initialize()
    hh_repository = HHVacancyRepository(tmp_path / "scout.db")
    hh_repository.initialize()
    hh_repository.add(sample_hh_vacancy("junior"))
    hh_repository.add(
        sample_hh_vacancy("senior").model_copy(
            update={"experience": "\u041e\u043f\u044b\u0442 3-6 \u043b\u0435\u0442"}
        )
    )
    client = FakeClient(
        [
            {
                "update_id": 111,
                "callback_query": {
                    "id": "callback-hh-experience",
                    "from": {"id": 42},
                    "message": {"message_id": 88, "chat": {"id": 42}},
                    "data": "hh:digest:20:0",
                },
            }
        ]
    )

    TelegramController(
        "secret", "42", repository, client, hh_repository=hh_repository
    ).process_updates()

    edit = next(payload for url, payload in client.calls if url.endswith("/editMessageText"))
    assert "vacancy/junior" in edit["text"]
    assert "vacancy/senior" not in edit["text"]


def test_hh_new_batch_button_opens_only_vacancies_from_that_batch(tmp_path) -> None:
    repository = ProjectRepository(tmp_path / "scout.db")
    repository.initialize()
    hh_repository = HHVacancyRepository(tmp_path / "scout.db")
    hh_repository.initialize()
    for vacancy_id in ("old", "new-1", "new-2"):
        hh_repository.add(sample_hh_vacancy(vacancy_id))
    batch_id = hh_repository.create_batch(["new-1", "new-2"])
    client = FakeClient(
        [
            {
                "update_id": 112,
                "callback_query": {
                    "id": "callback-hh-batch",
                    "from": {"id": 42},
                    "message": {"message_id": 89, "chat": {"id": 42}},
                    "data": f"hh:batch:{batch_id}:0",
                },
            }
        ]
    )

    TelegramController(
        "secret", "42", repository, client, hh_repository=hh_repository
    ).process_updates()

    edit = next(payload for url, payload in client.calls if url.endswith("/editMessageText"))
    assert edit["message_id"] == 89
    assert "vacancy/new-1" in edit["text"]
    assert "vacancy/new-2" in edit["text"]
    assert "vacancy/old" not in edit["text"]


def test_kwork_new_batch_button_opens_only_projects_from_that_batch(tmp_path) -> None:
    repository = ProjectRepository(tmp_path / "scout.db")
    repository.initialize()
    for source_id in ("old", "new-1", "new-2"):
        project = saved_project(repository).model_copy(
            update={
                "source_id": source_id,
                "title": f"Проект {source_id}",
                "url": f"https://kwork.ru/projects/{source_id}",
            }
        )
        repository.add_project(project)
    batch_id = repository.create_batch(["new-1", "new-2"])
    client = FakeClient(
        [
            {
                "update_id": 113,
                "callback_query": {
                    "id": "callback-kwork-batch",
                    "from": {"id": 42},
                    "message": {"message_id": 90, "chat": {"id": 42}},
                    "data": f"kwork:batch:{batch_id}:0",
                },
            }
        ]
    )

    TelegramController("secret", "42", repository, client).process_updates()

    edit = next(payload for url, payload in client.calls if url.endswith("/editMessageText"))
    assert edit["message_id"] == 90
    assert "projects/new-1" in edit["text"]
    assert "projects/new-2" in edit["text"]
    assert "projects/old" not in edit["text"]
    callbacks = [
        button.get("callback_data")
        for row in edit["reply_markup"]["inline_keyboard"]
        for button in row
    ]
    assert f"kwork:project:new-1:{batch_id}:0" in callbacks


def test_kwork_scan_error_edits_the_existing_message(tmp_path) -> None:
    repository = ProjectRepository(tmp_path / "scout.db")
    repository.initialize()
    client = FakeClient([])
    controller = TelegramController("secret", "42", repository, client)

    controller.send_scan_error(message_id=94)

    edit = next(payload for url, payload in client.calls if url.endswith("/editMessageText"))
    assert edit["message_id"] == 94
    assert "Kwork временно не отдал список проектов" in edit["text"]
    assert edit["reply_markup"]["inline_keyboard"][1][0]["callback_data"] == "scan:start"


def test_kwork_project_button_opens_ready_application_in_same_message(tmp_path) -> None:
    repository = ProjectRepository(tmp_path / "scout.db")
    repository.initialize()
    project = saved_project(repository)
    batch_id = repository.create_batch([project.source_id])
    client = FakeClient(
        [
            {
                "update_id": 114,
                "callback_query": {
                    "id": "callback-kwork-project",
                    "from": {"id": 42},
                    "message": {"message_id": 95, "chat": {"id": 42}},
                    "data": f"kwork:project:{project.source_id}:{batch_id}:0",
                },
            }
        ]
    )

    TelegramController("secret", "42", repository, client).process_updates()

    edit = next(payload for url, payload in client.calls if url.endswith("/editMessageText"))
    assert edit["message_id"] == 95
    assert "✉️ <b>Готовый отклик</b>" in edit["text"]
    assert "Готов обсудить задачу." in edit["text"]
    assert edit["reply_markup"]["inline_keyboard"][0][0]["copy_text"]["text"] == (
        "Готов обсудить задачу."
    )
    assert edit["reply_markup"]["inline_keyboard"][-1][1]["callback_data"] == (
        f"kwork:batch:{batch_id}:0"
    )


def test_kwork_selected_project_decision_keeps_back_to_batch_button(tmp_path) -> None:
    repository = ProjectRepository(tmp_path / "scout.db")
    repository.initialize()
    project = saved_project(repository)
    batch_id = repository.create_batch([project.source_id])
    client = FakeClient(
        [
            {
                "update_id": 115,
                "callback_query": {
                    "id": "callback-kwork-responded",
                    "from": {"id": 42},
                    "message": {"message_id": 96, "chat": {"id": 42}},
                    "data": (
                        f"kwork:decision:responded:{project.source_id}:{batch_id}:0"
                    ),
                },
            }
        ]
    )

    TelegramController("secret", "42", repository, client).process_updates()

    assert repository.get_project(project.source_id).decision == "responded"
    edit = next(
        payload
        for url, payload in client.calls
        if url.endswith("/editMessageReplyMarkup")
    )
    assert "выбрано" in edit["reply_markup"]["inline_keyboard"][1][0]["text"]
    assert edit["reply_markup"]["inline_keyboard"][-1][1]["callback_data"] == (
        f"kwork:batch:{batch_id}:0"
    )
