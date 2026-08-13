import re


class HHRuleMatcher:
    _title_terms = (
        "backend",
        "back-end",
        "frontend",
        "front-end",
        "fullstack",
        "full-stack",
        "python",
        "javascript",
        "typescript",
        "react",
        "next.js",
        "telegram-бот",
        "telegram bot",
        "чат-бот",
        "автоматизац",
        "интеграц",
        "ai-инженер",
        "инженер ии",
        "ai-разработчик",
        "ai developer",
        "ai engineer",
    )
    _generic_developer_terms = (
        "developer",
        "разработчик",
        "программист",
    )
    _profile_body_terms = (
        "python",
        "javascript",
        "typescript",
        "react",
        "next.js",
        "fastapi",
        "django",
        "rest api",
        "telegram",
        "telegram-бот",
        "чат-бот",
        "интеграц",
        "автоматизац",
        "парсинг",
    )
    _excluded_titles = (
        "техническ поддержки",
        "technical support",
        "служб поддержки",
        "тестировщик",
        " qa ",
        "дизайнер",
        "менеджер",
        "аналитик",
        "analyst",
        "руководитель",
        "системный администратор",
        "курьер",
        "продавец",
    )

    def accepts(self, vacancy) -> bool:
        experience_years = [
            int(value) for value in re.findall(r"\d+", vacancy.experience or "")
        ]
        if experience_years and experience_years[0] >= 3:
            return False
        title = f" {vacancy.title.casefold()} "
        if any(term in title for term in self._excluded_titles):
            return False
        if any(term in title for term in self._title_terms):
            return True
        body = f"{vacancy.requirement} {vacancy.responsibility}".casefold()
        is_developer_role = any(term in title for term in self._generic_developer_terms)
        has_profile_technology = any(term in body for term in self._profile_body_terms)
        return is_developer_role and has_profile_technology
