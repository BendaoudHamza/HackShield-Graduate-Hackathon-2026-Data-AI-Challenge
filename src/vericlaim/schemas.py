"""Pydantic schemas aligned with contracts/evidence-store.schema.json and RESULTS_EXPECTATIONS.md."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


SourceType = Literal["form", "image", "pdf", "audio", "contract"]
ConsistencyStatus = Literal["consistent", "ambiguous", "inconsistent"]
DecisionType = Literal["covered", "not_covered", "undetermined"]
RouteType = Literal["automatic", "human_review", "fraud_review"]
FraudRiskLevel = Literal["low", "medium", "high", "unknown"]
ErrorState = Literal[
    "invalid_input",
    "low_quality",
    "extraction_failed",
    "citation_invalid",
    "needs_human_review",
]


class EvidenceItem(BaseModel):
    evidence_id: str = Field(..., pattern=r"^ev-[a-z0-9-]+$")
    source_type: SourceType
    source_ref: str = ""
    claim: str
    confidence: float = Field(..., ge=0.0, le=1.0)
    attributes: dict[str, Any] = Field(default_factory=dict)


class FraudAssessment(BaseModel):
    score: float = Field(..., ge=0.0, le=1.0)
    signals: list[str] = Field(default_factory=list)
    risk_level: FraudRiskLevel = "low"


class ConsistencyReport(BaseModel):
    status: ConsistencyStatus = "consistent"
    issues: list[str] = Field(default_factory=list)


class EvidenceStore(BaseModel):
    claim_id: str
    domain: Literal["auto"] = "auto"
    evidences: list[EvidenceItem] = Field(default_factory=list)
    fraud: FraudAssessment = Field(default_factory=lambda: FraudAssessment(score=0.0, signals=[]))
    consistency: ConsistencyReport = Field(default_factory=ConsistencyReport)

    def valid_citation_ids(self) -> set[str]:
        """All valid citation IDs: every evidence_id + any referenced contract clause_id."""
        ids = {ev.evidence_id for ev in self.evidences}
        for ev in self.evidences:
            clause_id = ev.attributes.get("clause_id")
            if isinstance(clause_id, str) and clause_id:
                ids.add(clause_id)
        return ids

    def to_contract_dict(self) -> dict[str, Any]:
        """Serialize strictly matching contracts/evidence-store.schema.json."""
        return {
            "claim_id": self.claim_id,
            "domain": self.domain,
            "evidences": [ev.model_dump() for ev in self.evidences],
            "fraud": {
                "score": self.fraud.score,
                "signals": self.fraud.signals,
            },
            "consistency": self.consistency.model_dump(),
        }


class ArbiterDecision(BaseModel):
    """Structured output returned by the Blind Arbiter (Gemini or deterministic fallback)."""

    decision: DecisionType
    route: RouteType
    eligible_amount_eur: float | None = None
    citations: list[str] = Field(default_factory=list)
    confidence: float = Field(..., ge=0.0, le=1.0)
    needs_human_review: bool
    explanation: str
    letter_draft: str = ""

    @field_validator("citations")
    @classmethod
    def strip_citations(cls, value: list[str]) -> list[str]:
        return [c.strip() for c in value if c and c.strip()]


class DecisionOutput(BaseModel):
    """Final observable output for a claim (RESULTS_EXPECTATIONS.md)."""

    claim_id: str
    decision: DecisionType
    route: RouteType
    fraud_score: float = Field(..., ge=0.0, le=1.0)
    fraud_risk: FraudRiskLevel
    fraud_signals: list[str] = Field(default_factory=list)
    eligible_amount_eur: float | None = None
    citations: list[str] = Field(default_factory=list)
    confidence: float = Field(..., ge=0.0, le=1.0)
    needs_human_review: bool
    explanation: str
    letter_draft: str = ""
    error_state: ErrorState | None = None
    latency_ms: float = 0.0
    mode: Literal["gemini", "fallback_deterministic"] = "fallback_deterministic"
