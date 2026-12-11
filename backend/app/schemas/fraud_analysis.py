from typing import Literal

from pydantic import BaseModel, Field


class FraudSignal(BaseModel):
    code: str
    explanation: str
    evidence_ids: list[str]
    source: Literal["rule", "groq"] = "rule"


class FraudAnalysisResult(BaseModel):
    claim_id: str
    score: float | None = Field(ge=0, le=1)
    risk_level: Literal["low", "moderate", "high", "unknown"]
    signals: list[FraudSignal] = Field(default_factory=list)
    unavailable_checks: list[str] = Field(default_factory=list)
    review_threshold: float
    method: Literal["prototype_rules"] = "prototype_rules"
