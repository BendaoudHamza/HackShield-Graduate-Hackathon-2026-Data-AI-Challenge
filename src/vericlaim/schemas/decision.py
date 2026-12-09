"""Decision, PolicyClause, CitationValidation, Telemetry, and Pipeline output schemas."""

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

from vericlaim.schemas.claim_input import ErrorState
from vericlaim.schemas.evidence_store import EvidenceStore


class CoverageDecision(StrEnum):
    """Claim coverage outcomes matching expected-results.json & RESULTS_EXPECTATIONS.md."""

    COVERED = "covered"
    NOT_COVERED = "not_covered"
    UNDETERMINED = "undetermined"


class RouteDecision(StrEnum):
    """Deterministic workflow routing targets."""

    AUTOMATIC = "automatic"
    HUMAN_REVIEW = "human_review"
    FRAUD_REVIEW = "fraud_review"


class FraudRiskLevel(StrEnum):
    """Categorical fraud risk level matching expected-results.json."""

    LOW = "low"
    UNKNOWN = "unknown"
    HIGH = "high"


class PolicyClause(BaseModel):
    """Structured policy clause chunk parsed from the contract markdown."""

    clause_id: str = Field(description="Clause ID such as C-01..C-05.")
    title: str
    text: str
    score: float = Field(default=0.0, description="Hybrid RAG relevance score.")


class CitationValidationResult(BaseModel):
    """Result of the 3-level citation & grounding validator."""

    valid: bool
    missing_evidence_ids: list[str] = Field(default_factory=list)
    missing_clause_ids: list[str] = Field(default_factory=list)
    grounding_errors: list[str] = Field(default_factory=list)


class DecisionOutput(BaseModel):
    """Final structured decision matching RESULTS_EXPECTATIONS.md & expected-results.json."""

    claim_id: str
    decision: CoverageDecision
    route: RouteDecision
    fraud_score: float = Field(ge=0.0, le=1.0)
    fraud_risk: FraudRiskLevel
    fraud_signals: list[str] = Field(default_factory=list)
    eligible_amount_eur: float | None = Field(default=None, ge=0.0)
    citations: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    needs_human_review: bool
    explanation: str


class StageTelemetry(BaseModel):
    """Per-stage execution metrics for LLMOps observability and PDF reporting."""

    stage: str
    status: str = "ok"
    latency_ms: float = Field(ge=0.0)
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    cost_usd: float = Field(default=0.0, ge=0.0)
    used_llm: bool = False
    routed_via: str | None = None
    error_state: ErrorState | None = None
    detail: str | None = None


class PipelineResult(BaseModel):
    """Complete end-to-end execution result returned by the orchestrator."""

    claim_id: str
    decision: DecisionOutput
    evidence_store: EvidenceStore | None = None
    retrieved_clauses: list[PolicyClause] = Field(default_factory=list)
    error_states: list[ErrorState] = Field(default_factory=list)
    error_details: list[str] = Field(default_factory=list)
    citation_validation: CitationValidationResult | None = None
    draft_letter: str = ""
    stage_telemetry: list[StageTelemetry] = Field(default_factory=list)
    total_latency_ms: float = Field(default=0.0, ge=0.0)
    total_cost_usd: float = Field(default=0.0, ge=0.0)
    schema_retries: int = Field(default=0, ge=0)


class HumanReviewRecord(BaseModel):
    """SQLite persisted human review decision / override record."""

    claim_id: str
    route: str
    decision: str
    fraud_score: float
    fraud_risk: str
    status: str = "pending"
    reviewer_decision: str | None = None
    reviewer_notes: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
