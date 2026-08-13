from typing import Literal

from pydantic import BaseModel, Field


class ProjectCandidate(BaseModel):
    source_id: str
    title: str
    description: str
    budget: str | None = None
    deadline: str | None = None
    category: str | None = None
    customer_info: str | None = None
    published_at: str | None = None
    url: str


class StoredProject(ProjectCandidate):
    status: str = "new"
    analysis_json: str | None = None
    decision: Literal["pending", "responded", "rejected"] = "pending"
    discovered_at: str | None = None
    decision_at: str | None = None


class EstimatedHours(BaseModel):
    min: float | None = None
    realistic: float | None = None
    max: float | None = None
    confidence: Literal["low", "medium", "high"] = "low"


class BudgetAssessment(BaseModel):
    level: Literal["very_low", "low", "fair", "good", "unknown"] = "unknown"
    comment: str = ""
    estimated_effective_rate_rub: float | None = None


class RecommendedPrice(BaseModel):
    min: int | None = None
    max: int | None = None
    comment: str = ""


class ProjectAnalysis(BaseModel):
    is_programming_project: bool
    score: int = Field(ge=0, le=100)
    verdict: Literal["apply", "clarify", "skip"]
    priority: Literal["hot", "normal", "low"]
    summary: str = ""
    customer_goal: str = ""
    proposed_solution: str = ""
    required_skills: list[str] = Field(default_factory=list)
    suggested_technologies: list[str] = Field(default_factory=list)
    estimated_hours: EstimatedHours = Field(default_factory=EstimatedHours)
    budget_assessment: BudgetAssessment = Field(default_factory=BudgetAssessment)
    strengths: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    hidden_scope: list[str] = Field(default_factory=list)
    required_access: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    questions_for_customer: list[str] = Field(default_factory=list)
    recommended_price_rub: RecommendedPrice = Field(default_factory=RecommendedPrice)
    application_draft: str = ""
    short_reason: str = ""
