from kwork_scout.models import ProjectCandidate
from kwork_scout.rules_analyzer import RuleBasedProjectAnalyzer, _budget_rubles


def project(
    title: str,
    description: str = "",
    budget: str = "10 000 ₽",
    category: str = "Разработка и IT",
) -> ProjectCandidate:
    return ProjectCandidate(
        source_id="123",
        title=title,
        description=description or title,
        budget=budget,
        category=category,
        url="https://kwork.ru/projects/123/view",
    )


def test_selects_clear_programming_project() -> None:
    analysis = RuleBasedProjectAnalyzer().analyze(
        project(
            "Разработать Telegram-бота на Python",
            "Нужны REST API, база данных и интеграция с Telegram",
            "25 000 ₽",
        )
    )

    assert analysis.is_programming_project is True
    assert analysis.verdict == "apply"
    assert analysis.score >= 70
    assert analysis.priority == "hot"
    assert "Python" in analysis.suggested_technologies
    assert 1 <= len(analysis.application_draft) <= 256


def test_skips_non_programming_stream_work() -> None:
    analysis = RuleBasedProjectAnalyzer().analyze(
        project("Помощь на игровой стрим Twitch, один эфир")
    )

    assert analysis.is_programming_project is False
    assert analysis.verdict == "skip"
    assert analysis.priority == "low"


def test_blocks_dangerous_automation() -> None:
    analysis = RuleBasedProjectAnalyzer().analyze(
        project("Бот для массовой рассылки спама и обхода CAPTCHA")
    )

    assert analysis.verdict == "skip"
    assert analysis.score <= 20
    assert analysis.risks


def test_skips_vacancy_outreach_even_in_it_category() -> None:
    analysis = RuleBasedProjectAnalyzer().analyze(
        project(
            "Отклики на вакансии, аутрич",
            category="Разработка и IT > Скрипты, боты и mini apps > ИИ-боты",
        )
    )

    assert analysis.is_programming_project is False
    assert analysis.verdict == "skip"


def test_does_not_treat_attached_photos_as_application_development() -> None:
    analysis = RuleBasedProjectAnalyzer().analyze(
        project(
            "Фотореалистично добавить объект в Photoshop",
            "Выполнить монтаж объекта на приложенных фотографиях с правильной перспективой.",
            category="Дизайн",
        )
    )

    assert analysis.is_programming_project is False
    assert analysis.verdict == "skip"


def test_skips_customer_search_even_when_description_mentions_integrations() -> None:
    analysis = RuleBasedProjectAnalyzer().analyze(
        project(
            "Приводи клиентов на AI-автоматизацию",
            "Ищу партнёра для поиска клиентов. Делаю Telegram-боты и интеграции с CRM.",
            category="Бизнес и жизнь",
        )
    )

    assert analysis.is_programming_project is False
    assert analysis.verdict == "skip"


def test_does_not_find_api_inside_russian_word_napishite() -> None:
    analysis = RuleBasedProjectAnalyzer().analyze(
        project(
            "Установить 1С на сервер",
            "Перенести базу 1С на Windows. В отклике напишите опыт и сроки.",
        )
    )

    assert analysis.is_programming_project is False
    assert analysis.verdict == "skip"


def test_budget_parser_uses_desired_amount_instead_of_joining_two_prices() -> None:
    assert _budget_rubles(
        "Желаемый бюджет: до 3 000 ₽ Допустимый: до 9 000 ₽"
    ) == 3000


def test_skips_sale_of_finished_game_even_if_description_mentions_integration() -> None:
    analysis = RuleBasedProjectAnalyzer().analyze(
        project(
            "Продажа игры",
            "Нужно найти покупателя на готовый мобильный игровой проект. Проект готов к интеграции.",
        )
    )

    assert analysis.is_programming_project is False
    assert analysis.verdict == "skip"


def test_skips_web_design_without_development() -> None:
    analysis = RuleBasedProjectAnalyzer().analyze(
        project(
            "Дизайн сайта в Figma",
            "Нужно нарисовать дизайн лендинга и передать макет в Figma.",
            category="Дизайн",
        )
    )

    assert analysis.is_programming_project is False
    assert analysis.verdict == "skip"
