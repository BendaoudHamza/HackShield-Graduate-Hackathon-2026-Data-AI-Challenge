"""Typed contracts for the Evidence-First VeriClaim pipeline.

The five top-level fields of :class:`EvidenceStore` intentionally mirror the
official JSON Schema in ``contracts/evidence-store.schema.json``. Enrichment
objects such as relations and review records remain outside that object so the
official exchange contract stays stable.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator


EvidenceId = Annotated[str, Field(pattern=r"^ev-[a-z0-9-]+$")]


class StrictModel(BaseModel):
    """Base model used for internal contracts that must reject unknown fields."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SourceType(StrEnum):
    FORM = "form"
    IMAGE = "image"
    PDF = "pdf"
    AUDIO = "audio"
    CONTRACT = "contract"


class ConsistencyStatus(StrEnum):
    CONSISTENT = "consistent"
    AMBIGUOUS = "ambiguous"
    INCONSISTENT = "inconsistent"


class AgentStatus(StrEnum):
    SUCCESS = "success"
    PARTIAL = "partial"
    FAILURE = "failure"
    SKIPPED = "skipped"


class AgentEventType(StrEnum):
    PENDING = "pending"
    STARTED = "started"
    RETRYING = "retrying"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


class Severity(StrEnum):
    NONE = "none"
    MINOR = "minor"
    MODERATE = "moderate"
    SEVERE = "severe"
    UNKNOWN = "unknown"


class PipelineErrorCode(StrEnum):
    INVALID_INPUT = "invalid_input"
    LOW_QUALITY = "low_quality"
    EXTRACTION_FAILED = "extraction_failed"
    CITATION_INVALID = "citation_invalid"
    NEEDS_HUMAN_REVIEW = "needs_human_review"
    TIMEOUT = "timeout"
    PROVIDER_UNAVAILABLE = "provider_unavailable"
    INTERNAL_ERROR = "internal_error"


class Decision(StrEnum):
    COVERED = "covered"
    NOT_COVERED = "not_covered"
    UNDETERMINED = "undetermined"


class DecisionRoute(StrEnum):
    AUTOMATIC = "automatic"
    HUMAN_REVIEW = "human_review"
    FRAUD_REVIEW = "fraud_review"


class RelationType(StrEnum):
    SUPPORTS = "supports"
    CONTRADICTS = "contradicts"
    DERIVED_FROM = "derived_from"
    APPLIES_TO = "applies_to"
    RAISES_RISK = "raises_risk"
    REFERENCED_BY = "referenced_by"


class Evidence(StrictModel):
    evidence_id: EvidenceId
    source_type: SourceType
    source_ref: str | None = Field(default=None, min_length=1)
    claim: str = Field(min_length=1)
    confidence: float = Field(ge=0.0, le=1.0)
    attributes: dict[str, JsonValue] = Field(default_factory=dict)


class FraudAssessment(StrictModel):
    """Official EvidenceStore fraud block.

    ``score`` is a bounded risk indicator. It is not represented as a
    calibrated probability unless a separately documented calibration exists.
    """

    score: float = Field(ge=0.0, le=1.0)
    signals: list[str] = Field(default_factory=list)


class FraudSignal(StrictModel):
    signal_id: Annotated[str, Field(pattern=r"^fraud-[a-z0-9-]+$")]
    code: str = Field(min_length=1)
    risk_level: Literal["low", "medium", "high", "unknown"]
    contribution: float = Field(ge=0.0, le=1.0)
    evidence_ids: list[EvidenceId] = Field(default_factory=list)
    explanation: str = Field(min_length=1)
    is_deterministic: bool = True


class ContractClause(StrictModel):
    clause_id: Annotated[str, Field(pattern=r"^C-\d{2}$")]
    title: str = Field(min_length=1)
    text: str = Field(min_length=1)
    source_ref: str = Field(min_length=3)
    score: float | None = Field(default=None, ge=0.0)


class LetterDraft(StrictModel):
    claim_id: str = Field(min_length=1)
    letter_type: Literal["acceptance", "denial", "request_documents", "human_review"]
    subject: str = Field(min_length=1)
    body: str = Field(min_length=1)
    decision_citations: list[str] = Field(default_factory=list)
    status: Literal["draft"] = "draft"


class ConsistencyAssessment(StrictModel):
    status: ConsistencyStatus
    issues: list[str] = Field(default_factory=list)


class EvidenceStore(StrictModel):
    claim_id: str = Field(min_length=1)
    domain: Literal["auto"] = "auto"
    evidences: list[Evidence] = Field(default_factory=list)
    fraud: FraudAssessment
    consistency: ConsistencyAssessment

    @model_validator(mode="after")
    def evidence_ids_are_unique(self) -> "EvidenceStore":
        evidence_ids = [item.evidence_id for item in self.evidences]
        if len(evidence_ids) != len(set(evidence_ids)):
            raise ValueError("evidence_id values must be unique within an EvidenceStore")
        return self

    def to_official_dict(self) -> dict[str, JsonValue]:
        """Serialize every required official field, including defaulted fields."""

        return self.model_dump(mode="json", exclude_none=False, exclude_unset=False)


class EvidenceRelation(StrictModel):
    relation_id: Annotated[str, Field(pattern=r"^rel-[a-z0-9-]+$")]
    source_id: str = Field(min_length=1)
    target_id: str = Field(min_length=1)
    relation_type: RelationType
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    explanation: str = Field(min_length=1)
    attributes: dict[str, JsonValue] = Field(default_factory=dict)


class AgentError(StrictModel):
    code: PipelineErrorCode
    message: str = Field(min_length=1)
    retryable: bool = False
    details: dict[str, JsonValue] = Field(default_factory=dict)


class AgentMetrics(StrictModel):
    latency_ms: float = Field(ge=0.0)
    attempts: int = Field(default=1, ge=1)
    model: str | None = None
    prompt_tokens: int | None = Field(default=None, ge=0)
    completion_tokens: int | None = Field(default=None, ge=0)
    estimated_cost_usd: float | None = Field(default=None, ge=0.0)


class AgentResult(StrictModel):
    agent_name: str = Field(min_length=1)
    claim_id: str = Field(min_length=1)
    status: AgentStatus
    evidences: list[Evidence] = Field(default_factory=list)
    relations: list[EvidenceRelation] = Field(default_factory=list)
    errors: list[AgentError] = Field(default_factory=list)
    metrics: AgentMetrics

    @model_validator(mode="after")
    def result_is_coherent(self) -> "AgentResult":
        evidence_ids = [item.evidence_id for item in self.evidences]
        if len(evidence_ids) != len(set(evidence_ids)):
            raise ValueError("an AgentResult cannot contain duplicate evidence_id values")
        if self.status is AgentStatus.FAILURE and not self.errors:
            raise ValueError("a failed AgentResult must include at least one AgentError")
        return self


class AgentEvent(StrictModel):
    event_id: Annotated[str, Field(pattern=r"^evt-[a-z0-9-]+$")]
    run_id: Annotated[str, Field(pattern=r"^run-[a-z0-9-]+$")]
    claim_id: str = Field(min_length=1)
    agent_name: str = Field(min_length=1)
    event_type: AgentEventType
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    attempt: int = Field(default=1, ge=1)
    latency_ms: float | None = Field(default=None, ge=0.0)
    error_code: PipelineErrorCode | None = None
    evidence_ids: list[EvidenceId] = Field(default_factory=list)

    @model_validator(mode="after")
    def event_fields_match_type(self) -> "AgentEvent":
        if self.event_type is AgentEventType.FAILED and self.error_code is None:
            raise ValueError("a failed event must include error_code")
        if self.event_type not in {AgentEventType.FAILED, AgentEventType.RETRYING} and self.error_code is not None:
            raise ValueError("error_code is only valid for failed or retrying events")
        return self


class DecisionAssertion(StrictModel):
    assertion_id: Annotated[str, Field(pattern=r"^assert-[a-z0-9-]+$")]
    text: str = Field(min_length=1)
    evidence_ids: list[EvidenceId] = Field(default_factory=list)
    clause_ids: list[Annotated[str, Field(pattern=r"^C-\d{2}$")]] = Field(default_factory=list)

    @model_validator(mode="after")
    def assertion_has_support(self) -> "DecisionAssertion":
        if not self.evidence_ids and not self.clause_ids:
            raise ValueError("a decision assertion must cite evidence or a contract clause")
        return self


class DecisionResult(StrictModel):
    claim_id: str = Field(min_length=1)
    decision: Decision
    route: DecisionRoute
    fraud_score: float | None = Field(default=None, ge=0.0, le=1.0)
    fraud_signals: list[str] = Field(default_factory=list)
    eligible_amount_eur: float | None = Field(default=None, ge=0.0)
    citations: list[str] = Field(min_length=1)
    confidence: float = Field(ge=0.0, le=1.0)
    needs_human_review: bool
    explanation: str = Field(min_length=1)
    assertions: list[DecisionAssertion] = Field(default_factory=list)

    @model_validator(mode="after")
    def routing_is_coherent(self) -> "DecisionResult":
        if len(self.citations) != len(set(self.citations)):
            raise ValueError("decision citations must be unique")
        if self.route is DecisionRoute.AUTOMATIC and self.needs_human_review:
            raise ValueError("an automatic decision cannot require human review")
        if self.route is not DecisionRoute.AUTOMATIC and not self.needs_human_review:
            raise ValueError("human and fraud review routes must require human review")
        if self.decision is not Decision.COVERED and self.eligible_amount_eur is not None:
            raise ValueError("only a covered decision may expose an eligible amount")
        return self


class CitationValidationResult(StrictModel):
    valid: bool
    existence_valid: bool
    provenance_valid: bool
    relevance_valid: bool | None = None
    invalid_citations: list[str] = Field(default_factory=list)
    messages: list[str] = Field(default_factory=list)


class ReviewAction(StrEnum):
    REQUEST_DOCUMENTS = "request_documents"
    CONFIRM = "confirm"
    OVERRIDE = "override"


class ReviewRecord(StrictModel):
    review_id: Annotated[str, Field(pattern=r"^rev-[a-z0-9-]+$")]
    claim_id: str = Field(min_length=1)
    reviewer_id: str = Field(min_length=1)
    action: ReviewAction
    reason: str = Field(min_length=1)
    decision_before: DecisionResult | None = None
    decision_after: DecisionResult | None = None
    requested_documents: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class AttachmentRef(StrictModel):
    """Reference available only to ingestion and specialist agents."""

    attachment_id: str = Field(min_length=1)
    media_type: SourceType
    path: str = Field(min_length=1)
    filename: str | None = Field(default=None, min_length=1)
    content_type: str | None = Field(default=None, min_length=1)
    size_bytes: int | None = Field(default=None, ge=0)
    sha256: Annotated[str | None, Field(default=None, pattern=r"^[a-f0-9]{64}$")]
    source_ref_base: str | None = Field(default=None, min_length=1)


class SourceDescriptor(StrictModel):
    source_id: str = Field(min_length=1)
    source_type: SourceType
    source_ref_base: str = Field(min_length=1)
    sha256: Annotated[str | None, Field(default=None, pattern=r"^[a-f0-9]{64}$")]
    allowed_locators: list[str] = Field(default_factory=list)
    trusted_content: dict[str, str] = Field(default_factory=dict)


class AgentInput(StrictModel):
    claim_id: str = Field(min_length=1)
    domain: str = Field(min_length=1)
    form_data: dict[str, JsonValue] = Field(default_factory=dict)
    attachments: list[AttachmentRef] = Field(default_factory=list)
    run_id: Annotated[str | None, Field(default=None, pattern=r"^run-[a-z0-9-]+$")]


class ArbiterInput(StrictModel):
    """Strict blind-arbiter boundary: no raw path or attachment is accepted."""

    evidence_store: EvidenceStore
    relations: list[EvidenceRelation] = Field(default_factory=list)
