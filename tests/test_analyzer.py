import json
from types import SimpleNamespace

from kwork_scout.analyzer import OpenAIProjectAnalyzer
from kwork_scout.models import ProjectAnalysis, ProjectCandidate


def test_analyzer_requests_and_returns_structured_analysis() -> None:
    expected = ProjectAnalysis(
        is_programming_project=True,
        score=87,
        verdict="apply",
        priority="hot",
        summary="Нужен Telegram-бот для записи клиентов.",
        application_draft="Предлагаю реализовать бота и подключить таблицу.",
        short_reason="Задача соответствует специализации.",
    )

    class FakeResponses:
        def __init__(self) -> None:
            self.arguments = None

        def parse(self, **kwargs):
            self.arguments = kwargs
            return SimpleNamespace(output_parsed=expected)

    responses = FakeResponses()
    client = SimpleNamespace(responses=responses)
    project = ProjectCandidate(
        source_id="123",
        title="Telegram-бот",
        description="Бот для записи клиентов",
        budget="5 000 ₽",
        url="https://kwork.ru/projects/123/view",
    )

    result = OpenAIProjectAnalyzer(client, model="gpt-5.6-terra").analyze(project)

    assert result == expected
    assert responses.arguments["model"] == "gpt-5.6-terra"
    assert responses.arguments["text_format"] is ProjectAnalysis
    assert responses.arguments["reasoning"] == {"effort": "low"}
    payload = json.loads(responses.arguments["input"])
    assert payload["title"] == "Telegram-бот"
    assert payload["budget"] == "5 000 ₽"
    assert "не отправляй отклик автоматически" in responses.arguments["instructions"].lower()


def test_analyzer_limits_application_to_telegram_copy_button_size() -> None:
    expected = ProjectAnalysis(
        is_programming_project=True,
        score=80,
        verdict="apply",
        priority="hot",
        application_draft="А" * 500,
    )

    class FakeResponses:
        def parse(self, **kwargs):
            return SimpleNamespace(output_parsed=expected)

    client = SimpleNamespace(responses=FakeResponses())
    project = ProjectCandidate(
        source_id="123",
        title="Telegram-бот",
        description="Нужен бот",
        url="https://kwork.ru/projects/123",
    )

    result = OpenAIProjectAnalyzer(client).analyze(project)

    assert len(result.application_draft) == 256
    assert result.application_draft.endswith("…")
