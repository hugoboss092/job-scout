import json
from typing import Any

from kwork_scout.models import ProjectAnalysis, ProjectCandidate
from kwork_scout.prompts import KWORK_SCOUT_PROMPT


class OpenAIProjectAnalyzer:
    def __init__(
        self,
        client: Any,
        model: str = "gpt-5.6-terra",
        instructions: str = KWORK_SCOUT_PROMPT,
    ) -> None:
        self.client = client
        self.model = model
        self.instructions = instructions

    def analyze(self, project: ProjectCandidate) -> ProjectAnalysis:
        payload = project.model_dump(mode="json", exclude={"source_id"})
        response = self.client.responses.parse(
            model=self.model,
            instructions=self.instructions,
            input=json.dumps(payload, ensure_ascii=False),
            text_format=ProjectAnalysis,
            reasoning={"effort": "low"},
        )
        if response.output_parsed is None:
            raise RuntimeError("OpenAI не вернул структурированный анализ проекта")
        analysis = response.output_parsed
        draft = " ".join(analysis.application_draft.split())
        if len(draft) > 256:
            draft = draft[:255].rstrip() + "…"
        return analysis.model_copy(update={"application_draft": draft})
