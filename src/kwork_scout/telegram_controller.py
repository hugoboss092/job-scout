from dataclasses import dataclass
from typing import Any

import httpx

from kwork_scout.models import ProjectAnalysis
from kwork_scout.storage import ProjectRepository
from kwork_scout.hh_storage import HHVacancyRepository
from kwork_scout.hh_matcher import HHRuleMatcher
from kwork_scout.hh_telegram import (
    build_hh_batch_keyboard,
    build_hh_digest_keyboard,
    build_hh_menu_keyboard,
    build_hh_vacancy_keyboard,
    format_hh_dashboard,
    format_hh_batch,
    format_hh_digest,
    format_hh_list,
    format_hh_menu,
    format_hh_scan_result,
    format_hh_scan_error,
)
from kwork_scout.telegram import (
    build_kwork_batch_keyboard,
    build_kwork_selected_project_keyboard,
    build_inline_keyboard,
    build_main_menu_keyboard,
    format_dashboard,
    format_kwork_batch,
    format_kwork_selected_project,
    format_main_menu,
    format_project_list,
    format_scan_error,
    format_scan_result,
    build_source_menu_keyboard,
    format_source_menu,
)


@dataclass(frozen=True)
class InteractionSummary:
    processed: int = 0
    scan_requested: bool = False
    scan_message_id: int | None = None
    hh_scan_requested: bool = False
    hh_scan_message_id: int | None = None


class TelegramController:
    def __init__(
        self,
        token: str,
        chat_id: str,
        repository: ProjectRepository,
        client: Any | None = None,
        hh_repository: HHVacancyRepository | None = None,
    ) -> None:
        self.base_url = f"https://api.telegram.org/bot{token}"
        self.chat_id = str(chat_id)
        self.repository = repository
        self.hh_repository = hh_repository
        self.hh_matcher = HHRuleMatcher()
        self.client = client or httpx.Client(timeout=20)

    def process_updates(self) -> InteractionSummary:
        offset = int(self.repository.get_meta("telegram_offset") or "0")
        response = self._post(
            "getUpdates",
            {
                "offset": offset,
                "timeout": 0,
                "allowed_updates": ["message", "callback_query"],
            },
        )
        updates = response.json().get("result", [])
        processed = 0
        scan_requested = False
        scan_message_id = None
        hh_scan_requested = False
        hh_scan_message_id = None
        for update in updates:
            update_id = int(update["update_id"])
            try:
                handled, requested, hh_requested = self._handle_update(update)
                if handled:
                    processed += 1
                scan_requested = scan_requested or requested
                if requested:
                    scan_message_id = int(
                        update["callback_query"]["message"]["message_id"]
                    )
                hh_scan_requested = hh_scan_requested or hh_requested
                if hh_requested:
                    hh_scan_message_id = int(
                        update["callback_query"]["message"]["message_id"]
                    )
            finally:
                self.repository.set_meta("telegram_offset", str(update_id + 1))
        return InteractionSummary(
            processed=processed,
            scan_requested=scan_requested,
            scan_message_id=scan_message_id,
            hh_scan_requested=hh_scan_requested,
            hh_scan_message_id=hh_scan_message_id,
        )

    def _handle_update(self, update: dict[str, Any]) -> tuple[bool, bool, bool]:
        message = update.get("message")
        if message and self._authorized(message.get("chat", {}).get("id")):
            command = str(message.get("text", "")).split("@", 1)[0]
            if command == "/start":
                self.send_main_menu()
                return True, False, False
            if command == "/stats":
                self.send_dashboard()
                return True, False, False

        callback = update.get("callback_query")
        if not callback:
            return False, False, False
        callback_message = callback.get("message", {})
        if not self._authorized(callback_message.get("chat", {}).get("id")):
            return False, False, False

        data = str(callback.get("data", ""))
        if data == "menu:home":
            self._answer_callback(callback["id"], "Главное меню")
            self.send_main_menu(callback_message["message_id"])
            return True, False, False
        if data == "source:kwork":
            self._answer_callback(callback["id"], "Раздел Kwork")
            self.send_kwork_menu(callback_message["message_id"])
            return True, False, False
        if data == "source:hh":
            if self.hh_repository is None:
                self._answer_callback(callback["id"], "Раздел HH.ru ещё не настроен")
                return False, False, False
            self._answer_callback(callback["id"], "Раздел HH.ru")
            self.send_hh_menu(callback_message["message_id"])
            return True, False, False
        if data in {"stats", "menu:dashboard"}:
            self._answer_callback(callback["id"], "Статистика обновлена")
            self.send_dashboard(callback_message["message_id"])
            return True, False, False
        if data == "menu:projects":
            self._answer_callback(callback["id"], "Открываю проекты")
            self.send_projects(callback_message["message_id"])
            return True, False, False
        if data == "scan:start":
            self.repository.set_meta("search_active", "1")
            self._edit_main_menu(callback_message["message_id"], True)
            self._answer_callback(callback["id"], "Проверяю новые проекты Kwork…")
            return True, True, False
        if data == "scan:stop":
            self.repository.set_meta("search_active", "0")
            self._edit_main_menu(callback_message["message_id"], False)
            self._answer_callback(callback["id"], "Поиск остановлен")
            return True, False, False
        if data == "hh:vacancies" and self.hh_repository is not None:
            self._answer_callback(callback["id"], "Открываю вакансии HH.ru")
            self.send_hh_vacancies(callback_message["message_id"])
            return True, False, False
        if data == "hh:stats" and self.hh_repository is not None:
            self._answer_callback(callback["id"], "Статистика HH.ru обновлена")
            self.send_hh_dashboard(callback_message["message_id"])
            return True, False, False
        if data == "hh:digest:noop":
            self._answer_callback(callback["id"], "Подборка уже открыта")
            return True, False, False
        if data == "hh:batch:noop":
            self._answer_callback(callback["id"], "Эта страница уже открыта")
            return True, False, False
        if data == "kwork:batch:noop":
            self._answer_callback(callback["id"], "Эта страница уже открыта")
            return True, False, False
        if data.startswith("kwork:decision:"):
            parts = data.split(":")
            if len(parts) == 6 and parts[2] in {"responded", "rejected"}:
                decision = parts[2]
                source_id = parts[3]
                batch_id = int(parts[4])
                page = max(0, int(parts[5]))
                project = self.repository.get_project(source_id)
                if project is not None and project.analysis_json is not None:
                    self.repository.set_decision(source_id, decision)
                    analysis = ProjectAnalysis.model_validate_json(project.analysis_json)
                    self._post(
                        "editMessageReplyMarkup",
                        {
                            "chat_id": self.chat_id,
                            "message_id": callback_message["message_id"],
                            "reply_markup": build_kwork_selected_project_keyboard(
                                project,
                                analysis,
                                batch_id=batch_id,
                                page=page,
                                decision=decision,
                            ),
                        },
                    )
                    label = (
                        "Отмечено: откликнулся"
                        if decision == "responded"
                        else "Проект отклонён"
                    )
                    self._answer_callback(callback["id"], label)
                    return True, False, False
        if data.startswith("kwork:project:"):
            parts = data.split(":")
            if len(parts) == 5:
                source_id = parts[2]
                batch_id = int(parts[3])
                page = max(0, int(parts[4]))
                project = self.repository.get_project(source_id)
                if project is not None and project.analysis_json is not None:
                    analysis = ProjectAnalysis.model_validate_json(project.analysis_json)
                    self._send_or_edit(
                        format_kwork_selected_project(project, analysis),
                        build_kwork_selected_project_keyboard(
                            project,
                            analysis,
                            batch_id=batch_id,
                            page=page,
                            decision=project.decision,
                        ),
                        callback_message["message_id"],
                        disable_web_page_preview=True,
                    )
                    self._answer_callback(callback["id"], "Отклик готов")
                    return True, False, False
        if data.startswith("kwork:batch:"):
            parts = data.split(":")
            if len(parts) == 4:
                batch_id = int(parts[2])
                page = max(0, int(parts[3]))
                projects = self.repository.list_batch(batch_id)
                self._send_or_edit(
                    format_kwork_batch(projects, batch_id=batch_id, page=page),
                    build_kwork_batch_keyboard(
                        batch_id=batch_id,
                        total=len(projects),
                        page=page,
                        project_source_ids=[project.source_id for project in projects],
                    ),
                    callback_message["message_id"],
                    disable_web_page_preview=True,
                )
                self._answer_callback(callback["id"], "Открываю новые проекты Kwork")
                return True, False, False
        if data.startswith("hh:batch:") and self.hh_repository is not None:
            parts = data.split(":")
            if len(parts) == 4:
                batch_id = int(parts[2])
                page = max(0, int(parts[3]))
                vacancies = self.hh_repository.list_batch(batch_id)
                self._send_or_edit(
                    format_hh_batch(vacancies, batch_id=batch_id, page=page),
                    build_hh_batch_keyboard(
                        batch_id=batch_id,
                        total=len(vacancies),
                        page=page,
                    ),
                    callback_message["message_id"],
                    disable_web_page_preview=True,
                )
                self._answer_callback(callback["id"], "Открываю новые вакансии")
                return True, False, False
        if data.startswith("hh:digest:") and self.hh_repository is not None:
            parts = data.split(":")
            if len(parts) == 4 and parts[2] in {"20", "30", "40"}:
                limit = int(parts[2])
                page = max(0, int(parts[3]))
                self.send_hh_digest(
                    callback_message["message_id"],
                    limit=limit,
                    page=page,
                )
                self._answer_callback(callback["id"], f"Открыт топ-{limit}")
                return True, False, False
        if data == "hh:scan:start" and self.hh_repository is not None:
            self.repository.set_meta("hh_search_active", "1")
            self.send_hh_menu(callback_message["message_id"])
            self._answer_callback(callback["id"], "Проверяю HH.ru…")
            return True, False, True
        if data == "hh:scan:stop" and self.hh_repository is not None:
            self.repository.set_meta("hh_search_active", "0")
            self.send_hh_menu(callback_message["message_id"])
            self._answer_callback(callback["id"], "Поиск HH.ru остановлен")
            return True, False, False
        if data.startswith("hh:decision:") and self.hh_repository is not None:
            parts = data.split(":", 3)
            if len(parts) == 4:
                _, _, status, vacancy_id = parts
                vacancy = self.hh_repository.get(vacancy_id)
                if vacancy is not None:
                    self.hh_repository.set_status(vacancy_id, status)
                    self._post(
                        "editMessageReplyMarkup",
                        {
                            "chat_id": self.chat_id,
                            "message_id": callback_message["message_id"],
                            "reply_markup": build_hh_vacancy_keyboard(vacancy, status),
                        },
                    )
                    label = "Отмечено: откликнулся" if status == "applied" else "Вакансия скрыта"
                    self._answer_callback(callback["id"], label)
                    return True, False, False

        parts = data.split(":", 2)
        if len(parts) != 3 or parts[0] != "decision":
            self._answer_callback(callback["id"], "Неизвестное действие")
            return False, False, False
        _, decision, source_id = parts
        project = self.repository.get_project(source_id)
        if project is None or project.analysis_json is None:
            self._answer_callback(callback["id"], "Проект не найден")
            return False, False, False

        self.repository.set_decision(source_id, decision)
        analysis = ProjectAnalysis.model_validate_json(project.analysis_json)
        self._post(
            "editMessageReplyMarkup",
            {
                "chat_id": self.chat_id,
                "message_id": callback_message["message_id"],
                "reply_markup": build_inline_keyboard(project, analysis, decision),
            },
        )
        label = "Отмечено: откликнулся" if decision == "responded" else "Проект отклонён"
        self._answer_callback(callback["id"], label)
        return True, False, False

    def send_main_menu(self, message_id: int | None = None) -> None:
        self._send_or_edit(
            format_source_menu(),
            build_source_menu_keyboard(),
            message_id,
        )

    def send_kwork_menu(self, message_id: int | None = None) -> None:
        last_check = self.repository.get_meta("last_scan") or "ещё не выполнялась"
        search_active = self._search_active()
        self._send_or_edit(
            format_main_menu(last_check, search_active),
            build_main_menu_keyboard(search_active),
            message_id,
        )

    def send_hh_menu(self, message_id: int | None = None) -> None:
        last_check = self.repository.get_meta("hh_last_scan") or "ещё не выполнялась"
        active = self.repository.get_meta("hh_search_active") == "1"
        self._send_or_edit(
            format_hh_menu(last_check, active),
            build_hh_menu_keyboard(active),
            message_id,
        )

    def send_hh_vacancies(self, message_id: int | None = None) -> None:
        vacancies = self.hh_repository.list(limit=10) if self.hh_repository else []
        active = self.repository.get_meta("hh_search_active") == "1"
        self._send_or_edit(
            format_hh_list(vacancies),
            build_hh_menu_keyboard(active),
            message_id,
            disable_web_page_preview=True,
        )

    def send_hh_digest(
        self,
        message_id: int,
        limit: int = 20,
        page: int = 0,
    ) -> None:
        vacancies = self.hh_repository.list(limit=200) if self.hh_repository else []
        vacancies = [
            vacancy for vacancy in vacancies if self.hh_matcher.accepts(vacancy)
        ][:limit]
        self._send_or_edit(
            format_hh_digest(vacancies, limit=limit, page=page),
            build_hh_digest_keyboard(
                total=len(vacancies),
                limit=limit,
                page=page,
            ),
            message_id,
            disable_web_page_preview=True,
        )

    def send_hh_dashboard(self, message_id: int | None = None) -> None:
        if self.hh_repository is None:
            return
        active = self.repository.get_meta("hh_search_active") == "1"
        last_check = self.repository.get_meta("hh_last_scan") or "ещё не выполнялась"
        self._send_or_edit(
            format_hh_dashboard(self.hh_repository.stats(), last_check),
            build_hh_menu_keyboard(active),
            message_id,
        )

    def send_hh_scan_result(self, stats: Any, message_id: int | None = None) -> None:
        active = self.repository.get_meta("hh_search_active") == "1"
        self._send_or_edit(
            format_hh_scan_result(stats),
            build_hh_menu_keyboard(active),
            message_id,
        )

    def send_hh_scan_error(self, message_id: int | None = None) -> None:
        self._send_or_edit(
            format_hh_scan_error(),
            build_hh_menu_keyboard(False),
            message_id,
        )

    def send_projects(self, message_id: int | None = None) -> None:
        projects = self.repository.get_recent_projects()
        self._send_or_edit(
            format_project_list(projects),
            build_main_menu_keyboard(self._search_active()),
            message_id,
            disable_web_page_preview=True,
        )

    def send_scan_result(self, stats: Any, message_id: int | None = None) -> None:
        self._send_or_edit(
            format_scan_result(stats),
            build_main_menu_keyboard(self._search_active()),
            message_id,
        )

    def send_scan_error(self, message_id: int | None = None) -> None:
        self._send_or_edit(
            format_scan_error(),
            build_main_menu_keyboard(False),
            message_id,
        )

    def send_dashboard(self, message_id: int | None = None) -> None:
        stats = self.repository.get_daily_stats()
        last_check = self.repository.get_meta("last_scan") or "ещё не выполнялась"
        self._send_or_edit(
            format_dashboard(stats, last_check),
            build_main_menu_keyboard(self._search_active()),
            message_id,
        )

    def _edit_main_menu(self, message_id: int, search_active: bool) -> None:
        last_check = self.repository.get_meta("last_scan") or "ещё не выполнялась"
        self._send_or_edit(
            format_main_menu(last_check, search_active),
            build_main_menu_keyboard(search_active),
            message_id,
        )

    def _send_or_edit(
        self,
        text: str,
        reply_markup: dict[str, Any],
        message_id: int | None = None,
        disable_web_page_preview: bool = False,
    ) -> None:
        payload: dict[str, Any] = {
            "chat_id": self.chat_id,
            "text": text,
            "parse_mode": "HTML",
            "reply_markup": reply_markup,
        }
        if disable_web_page_preview:
            payload["disable_web_page_preview"] = True
        method = "sendMessage"
        if message_id is not None:
            method = "editMessageText"
            payload["message_id"] = message_id
        self._post(
            method,
            payload,
        )

    def _search_active(self) -> bool:
        return self.repository.get_meta("search_active") == "1"

    def _answer_callback(self, callback_id: str, text: str) -> None:
        try:
            self._post(
                "answerCallbackQuery",
                {"callback_query_id": callback_id, "text": text},
            )
        except httpx.HTTPStatusError as error:
            if error.response.status_code != 400:
                raise

    def _authorized(self, chat_id: Any) -> bool:
        return str(chat_id) == self.chat_id

    def _post(self, method: str, payload: dict[str, Any]) -> Any:
        response = self.client.post(f"{self.base_url}/{method}", json=payload)
        response.raise_for_status()
        return response
