from kwork_scout.hh_matcher import HHRuleMatcher
from kwork_scout.hh_models import HHVacancy


def vacancy(title: str, requirement: str = "", responsibility: str = "") -> HHVacancy:
    return HHVacancy(
        id="1",
        title=title,
        employer="Company",
        area="Moscow",
        url="https://hh.ru/vacancy/1",
        requirement=requirement,
        responsibility=responsibility,
    )


def test_accepts_vacancy_matching_developer_profile() -> None:
    matcher = HHRuleMatcher()

    assert matcher.accepts(
        vacancy(
            "Python backend developer",
            requirement="FastAPI, REST API, PostgreSQL",
        )
    )


def test_rejects_unrelated_role_that_only_mentions_python_in_description() -> None:
    matcher = HHRuleMatcher()

    assert not matcher.accepts(
        vacancy(
            "Специалист технической поддержки",
            requirement="Умение читать простые скрипты на Python",
        )
    )


def test_accepts_automation_role_with_multiple_profile_skills() -> None:
    matcher = HHRuleMatcher()

    assert matcher.accepts(
        vacancy(
            "Инженер по автоматизации",
            responsibility="Интеграция REST API и разработка Telegram-ботов",
        )
    )


def test_rejects_developer_role_from_another_stack() -> None:
    matcher = HHRuleMatcher()

    assert not matcher.accepts(
        vacancy(
            "Java Developer",
            requirement="Java, Spring, PostgreSQL",
            responsibility="Разработка и поддержка продукта",
        )
    )
    assert not matcher.accepts(
        vacancy(
            "C#/.NET Developer",
            requirement="C#, .NET",
            responsibility="Работа над корпоративным приложением",
        )
    )


def test_rejects_management_and_analytics_roles_with_python_in_description() -> None:
    matcher = HHRuleMatcher()

    assert not matcher.accepts(
        vacancy(
            "Руководитель группы разработки C",
            requirement="Знание Python будет плюсом",
            responsibility="Автоматизация работы команды",
        )
    )
    assert not matcher.accepts(
        vacancy(
            "Senior Data Analyst",
            requirement="Python, SQL, PostgreSQL",
        )
    )


def test_rejects_vacancies_requiring_at_least_three_years_experience() -> None:
    matcher = HHRuleMatcher()
    three_to_six = vacancy("Python backend developer").model_copy(
        update={"experience": "\u041e\u043f\u044b\u0442 3-6 \u043b\u0435\u0442"}
    )
    more_than_six = vacancy("Python backend developer").model_copy(
        update={"experience": "\u041e\u043f\u044b\u0442 \u0431\u043e\u043b\u0435\u0435 6 \u043b\u0435\u0442"}
    )

    assert not matcher.accepts(three_to_six)
    assert not matcher.accepts(more_than_six)


def test_accepts_vacancies_with_less_than_three_years_experience() -> None:
    matcher = HHRuleMatcher()
    no_experience = vacancy("Python backend developer").model_copy(
        update={"experience": "\u0411\u0435\u0437 \u043e\u043f\u044b\u0442\u0430"}
    )
    one_to_three = vacancy("Python backend developer").model_copy(
        update={"experience": "\u041e\u043f\u044b\u0442 1-3 \u0433\u043e\u0434\u0430"}
    )

    assert matcher.accepts(no_experience)
    assert matcher.accepts(one_to_three)
