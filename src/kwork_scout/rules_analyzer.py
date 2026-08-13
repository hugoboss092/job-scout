import re

from kwork_scout.models import (
    BudgetAssessment,
    EstimatedHours,
    ProjectAnalysis,
    ProjectCandidate,
)


_DANGEROUS_PATTERNS = (
    r"взлом",
    r"краж",
    r"фишинг",
    r"вредонос",
    r"(?:^|\W)спам(?:\W|$)",
    r"накрут",
    r"обход\w*\s+(?:captcha|капч|антифрод|защит)",
    r"несанкционирован",
    r"скрыт\w*\s+наблюд",
    r"мошен",
)

_SKILL_PATTERNS = (
    (r"telegram|телеграм", "Telegram Bot API"),
    (r"discord|дискорд", "Discord API"),
    (r"python", "Python"),
    (r"typescript", "TypeScript"),
    (r"javascript|node\.?(?:js)?", "JavaScript/Node.js"),
    (r"react", "React"),
    (r"next\.?js", "Next.js"),
    (r"\brest\b|\bapi\b|(?:^|\W)апи(?:\W|$)", "REST API"),
    (r"\bбот\w*\b|\bbot\b", "Боты"),
    (r"сайт|веб|web", "Веб-разработка"),
    (r"backend|бэкенд", "Backend"),
    (r"frontend|фронтенд", "Frontend"),
    (r"интеграц", "Интеграции"),
    (r"автоматизац", "Автоматизация"),
    (r"парс\w*|scrap", "Парсинг"),
    (r"баз\w*\s+данн|\bsql\b", "Базы данных"),
    (r"скрипт", "Скрипты"),
    (r"программ|доработ\w*\s+код|исправ\w*\s+ошиб", "Программирование"),
    (r"приложени\w*|\bmvp\b", "Разработка приложений"),
    (r"нейросет|comfyui|(?:^|\W)ии(?:\W|$)|(?:^|\W)ai(?:\W|$)", "AI-интеграции"),
    (r"\betl\b", "ETL"),
)

_NON_PROGRAMMING_PATTERNS = (
    r"игров\w*\s+стрим",
    r"прям\w*\s+эфир",
    r"восстанов\w*\s+файл\w*\s+архикад",
    r"отклик\w*\s+на\s+ваканс|аутрич",
    r"логотип|копирайт|озвучк|монтаж\w*\s+видео",
    r"фотореалистич\w*\s+(?:монтаж|добав)|монтаж\w*.*фотограф",
    r"приводи\w*\s+клиент|ищу\s+партн[её]ра\s+для\s+поиска\s+клиент",
    r"найти\s+покупател",
    r"дизайн\w*\s+(?:сайт|лендинг)|(?:дизайн|макет).*figma",
)


def _budget_rubles(value: str | None) -> int | None:
    if not value:
        return None
    first_amount = re.search(r"\d[\d\s]*", value)
    digits = re.sub(r"\D", "", first_amount.group(0)) if first_amount else ""
    return int(digits) if digits else None


class RuleBasedProjectAnalyzer:
    def analyze(self, project: ProjectCandidate) -> ProjectAnalysis:
        description = project.description.strip()
        text_parts = [project.title]
        if description and description.casefold() != project.title.casefold():
            text_parts.append(description)
        if project.category:
            text_parts.append(project.category)
        text = " ".join(text_parts).casefold()

        dangerous = [pattern for pattern in _DANGEROUS_PATTERNS if re.search(pattern, text)]
        if dangerous:
            return ProjectAnalysis(
                is_programming_project=True,
                score=5,
                verdict="skip",
                priority="low",
                summary="В проекте обнаружены признаки запрещённой или опасной автоматизации.",
                risks=["Задача может нарушать правила площадки, закон или права третьих лиц."],
                budget_assessment=BudgetAssessment(
                    level="unknown", comment="Бюджет не оценивается для опасной задачи."
                ),
                short_reason="Проект исключён локальным фильтром безопасности.",
            )

        skills = [label for pattern, label in _SKILL_PATTERNS if re.search(pattern, text)]
        explicitly_non_programming = any(
            re.search(pattern, text) for pattern in _NON_PROGRAMMING_PATTERNS
        )
        if not skills or explicitly_non_programming:
            return ProjectAnalysis(
                is_programming_project=False,
                score=15,
                verdict="skip",
                priority="low",
                summary="По данным email-уведомления задача не относится к целевому программированию.",
                budget_assessment=BudgetAssessment(
                    level="unknown", comment="Проект не прошёл тематический фильтр."
                ),
                short_reason="Не найдены подходящие признаки разработки.",
            )

        has_details = description.casefold() != project.title.casefold() and len(description) >= 40
        budget = _budget_rubles(project.budget)
        score = 45 + min(30, len(skills) * 6)
        score += 10 if has_details else 0
        if budget is not None:
            score += 10 if budget >= 20_000 else 5 if budget >= 5_000 else 0
        score = min(score, 95)

        verdict = "apply" if score >= 70 else "clarify"
        priority = "hot" if score >= 70 and (budget or 0) >= 10_000 else "normal"
        risks = [] if has_details else ["В email-дайджесте нет полного описания проекта."]
        questions = [
            "Пришлите полное техническое задание или подробное описание результата.",
            "Есть ли существующий код, документация и необходимые доступы?",
        ]
        technology_text = ", ".join(skills[:5])
        short_title = project.title[:80]
        application = (
            f"Здравствуйте! Задачу «{short_title}» понял. Предлагаю уточнить объём и затем "
            f"реализовать решение на {', '.join(skills[:3])}. Пришлите полное ТЗ и информацию "
            "о существующем коде или доступах. Готов обсудить детали."
        )
        if len(application) > 256:
            application = application[:255].rstrip() + "…"

        return ProjectAnalysis(
            is_programming_project=True,
            score=score,
            verdict=verdict,
            priority=priority,
            summary=f"Проект связан с направлениями: {technology_text}.",
            proposed_solution="Уточнить требования, затем реализовать и протестировать решение.",
            required_skills=skills,
            suggested_technologies=skills,
            estimated_hours=EstimatedHours(confidence="low"),
            budget_assessment=BudgetAssessment(
                level="unknown",
                comment="Без полного описания нельзя надёжно сопоставить бюджет и объём.",
            ),
            risks=risks,
            missing_information=["Полное описание проекта"] if not has_details else [],
            questions_for_customer=questions,
            application_draft=application,
            short_reason=f"Совпадение с профилем: {technology_text}.",
        )
