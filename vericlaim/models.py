"""Shared data models: the contract between agents, the arbiter, the orchestrator and eval/."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, computed_field

ErrorCode = Literal["invalid_input", "low_quality", "extraction_failed", "citation_invalid"]
RiskLevel = Literal["unknown", "low", "high"]
REVIEW_SCORE = 0.5


def risk_level(score: float | None) -> RiskLevel:
    if score is None:
        return "unknown"
    return "high" if score >= REVIEW_SCORE else "low"


class Evidence(BaseModel):
    """One structured finding (contracts/evidence-store.schema.json, evidences[])."""
    evidence_id: str = Field(pattern=r"^ev-[a-z0-9-]+$")
    source_type: Literal["form", "image", "pdf", "audio", "contract"]
    source_ref: str | None = None
    claim: str
    confidence: float = Field(ge=0, le=1)
    attributes: dict = {}


class AgentError(Exception):
    """A specialist failed in a known way; the orchestrator records it and keeps going."""
    def __init__(self, code: Literal["low_quality", "extraction_failed", "invalid_input"], detail: str):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


class Fraud(BaseModel):
    score: float = Field(ge=0, le=1)
    assessed: bool = True  # The EvidenceStore schema always requires a numeric score.
    notes: list[str] = []
    signals: list[str] = []
    evidence_ids: list[str] = []  # evidence behind the signals, so the arbiter can cite it

    @computed_field
    @property
    def risk(self) -> RiskLevel:
        return risk_level(self.score if self.assessed else None)


class Consistency(BaseModel):
    status: Literal["consistent", "ambiguous", "inconsistent"]
    issues: list[str] = []


class EvidenceStore(BaseModel):
    """The only thing the arbiter reads: never the raw files."""
    claim_id: str
    domain: Literal["auto"] = "auto"
    evidences: list[Evidence]
    fraud: Fraud
    consistency: Consistency


class Decision(BaseModel):
    claim_id: str
    decision: Literal["covered", "not_covered", "undetermined"]
    route: Literal["automatic", "human_review", "fraud_review"]
    fraud_score: float | None = Field(ge=0, le=1)
    fraud_signals: list[str]
    eligible_amount_eur: float | None
    citations: list[str]
    confidence: float = Field(ge=0, le=1)
    needs_human_review: bool
    explanation: str

    @computed_field
    @property
    def fraud_risk(self) -> RiskLevel:
        return risk_level(self.fraud_score)


class PipelineResult(BaseModel):
    decision: Decision
    evidence_store: dict
    status: str  # "ok", "needs_human_review" or an ErrorCode
    letter: str | None = None  # draft for review, never sent automatically
    errors: list[str] = []
    usage: list[dict] = []  # one {model, prompt_tokens, completion_tokens} per model call group, for cost
