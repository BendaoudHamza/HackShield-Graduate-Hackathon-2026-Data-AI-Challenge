"""Pydantic v2 models enforcing VeriClaim's EvidenceStore boundary and decision outputs."""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field


class ErrorCode(str, Enum):
    INVALID_INPUT = "invalid_input"
    LOW_QUALITY = "low_quality"
    EXTRACTION_FAILED = "extraction_failed"
    CITATION_INVALID = "citation_invalid"
    NEEDS_HUMAN_REVIEW = "needs_human_review"


class EvidenceItem(BaseModel):
    evidence_id: str = Field(pattern=r"^ev-[a-z0-9-]+$")
    source_type: Literal["form", "image", "pdf", "audio", "contract"]
    source_ref: Optional[str] = None
    claim: str
    confidence: float = Field(ge=0.0, le=1.0)
    attributes: dict[str, Any] = Field(default_factory=dict)


class FraudSummary(BaseModel):
    score: float = Field(ge=0.0, le=1.0)
    signals: list[str] = Field(default_factory=list)


class ConsistencySummary(BaseModel):
    status: Literal["consistent", "ambiguous", "inconsistent"]
    issues: list[str] = Field(default_factory=list)


class EvidenceStore(BaseModel):
    claim_id: str
    domain: Literal["auto"] = "auto"
    evidences: list[EvidenceItem] = Field(default_factory=list)
    fraud: FraudSummary = Field(default_factory=lambda: FraudSummary(score=0.0, signals=[]))
    consistency: ConsistencySummary = Field(
        default_factory=lambda: ConsistencySummary(status="consistent", issues=[])
    )

    def to_contract_dict(self) -> dict[str, Any]:
        """Serialize strictly matching contracts/evidence-store.schema.json."""
        return self.model_dump(exclude_none=True)

    def evidence_ids(self) -> set[str]:
        return {ev.evidence_id for ev in self.evidences}


class AttachmentSpec(BaseModel):
    type: Literal["image", "pdf", "audio", "unknown"]
    path: str
    resolved_path: Optional[str] = None


class PolicySpec(BaseModel):
    policy_id: str
    product: str = "auto-standard"
    effective_from: Optional[str] = None
    effective_to: Optional[str] = None
    coverage: list[str] = Field(default_factory=list)
    deductible_eur: float = 0.0


class NormalizedClaimInput(BaseModel):
    claim_id: str
    domain: str = "auto"
    declared_at: Optional[str] = None
    incident_date: Optional[str] = None
    incident_type: str = "collision"
    incident_location: Optional[str] = None
    incident_description: str = ""
    estimated_amount_eur: float = 0.0
    reported_by: str = "policyholder"
    policy: PolicySpec
    attachments: list[AttachmentSpec] = Field(default_factory=list)


class CallTelemetry(BaseModel):
    stage: str
    model: str
    latency_ms: float
    api_latency_ms: float = 0.0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    estimated_cost_usd: float = 0.0
    cached: bool = False
    fallback_used: bool = False


class PipelineTelemetry(BaseModel):
    total_latency_ms: float = 0.0
    uncached_api_latency_ms: float = 0.0
    total_prompt_tokens: int = 0
    total_completion_tokens: int = 0
    total_estimated_cost_usd: float = 0.0
    # Wall-clock time per pipeline stage, in execution order (intake, specialists, fraud, rag,
    # schema_gate, arbiter, guards_and_letter)
    stage_timings_ms: dict[str, float] = Field(default_factory=dict)
    calls: list[CallTelemetry] = Field(default_factory=list)


class RawArbiterOutput(BaseModel):
    decision: Literal["covered", "not_covered", "undetermined"]
    route: Literal["automatic", "human_review", "fraud_review"]
    evidence_citations: list[str] = Field(default_factory=list)
    clause_citations: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    explanation: str


class ClaimDecision(BaseModel):
    claim_id: str
    decision: Literal["covered", "not_covered", "undetermined"]
    route: Literal["automatic", "human_review", "fraud_review"]
    fraud_score: float = Field(ge=0.0, le=1.0)
    fraud_signals: list[str] = Field(default_factory=list)
    eligible_amount_eur: float = Field(ge=0.0)
    citations: list[str] = Field(default_factory=list)
    clause_citations: list[str] = Field(default_factory=list)
    evidence_citations: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    needs_human_review: bool
    error_states: list[ErrorCode] = Field(default_factory=list)
    explanation: str
    draft_letter: str = ""
    blind_arbiter_verified: bool = True
    human_review_disposition: Optional[dict[str, Any]] = None
    telemetry: PipelineTelemetry = Field(default_factory=PipelineTelemetry)
