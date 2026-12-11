"""HTTP request and response models for the versioned API contract."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from typing import Literal

from pydantic import Field, JsonValue, field_validator

from backend.evidence.models import (
    AgentEvent,
    DecisionResult,
    EvidenceStore,
    FraudSignal,
    StrictModel,
)


class ClaimState(StrEnum):
    CREATED = "created"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    NEEDS_HUMAN_REVIEW = "needs_human_review"
    FRAUD_REVIEW = "fraud_review"
    CANCELLED = "cancelled"


class HealthResponse(StrictModel):
    status: str = "ok"
    service: str = "vericlaim-api"
    api_version: str = "v1"


class CreateClaimRequest(StrictModel):
    claim_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9-]{1,62}$")
    domain: Literal["auto"] = "auto"
    form_data: dict[str, JsonValue] = Field(default_factory=dict)

    @field_validator("form_data")
    @classmethod
    def reject_mongodb_operator_keys(cls, value: dict[str, JsonValue]) -> dict[str, JsonValue]:
        def inspect(item: JsonValue) -> None:
            if isinstance(item, dict):
                for key, nested in item.items():
                    if key.startswith("$") or "." in key:
                        raise ValueError("form_data contains a forbidden key")
                    inspect(nested)
            elif isinstance(item, list):
                for nested in item:
                    inspect(nested)
        inspect(value)
        return value


class ClaimAcceptedResponse(StrictModel):
    claim_id: str
    state: ClaimState


class AttachmentResponse(StrictModel):
    attachment_id: str
    claim_id: str
    filename: str
    content_type: str
    media_type: str
    size_bytes: int
    sha256: str


class ProcessClaimResponse(StrictModel):
    claim_id: str
    state: ClaimState
    run_id: str


class ClaimStatusResponse(StrictModel):
    claim_id: str
    state: ClaimState
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    error_code: str | None = None


class ClaimSummary(StrictModel):
    claim_id: str
    domain: str
    state: ClaimState
    updated_at: datetime
    needs_human_review: bool = False


class ClaimDetail(ClaimSummary):
    form_data: dict[str, JsonValue] = Field(default_factory=dict)
    attachment_ids: list[str] = Field(default_factory=list)
    evidence_store: EvidenceStore | None = None
    decision: DecisionResult | None = None


class AllowedAttachment(StrictModel):
    source_type: str
    content_types: list[str]
    extensions: list[str]
    max_size_bytes: int


class EvaluationMetricsResponse(StrictModel):
    sample_size: int = Field(ge=0)
    decision_accuracy: float | None = Field(default=None, ge=0, le=1)
    routing_accuracy: float | None = Field(default=None, ge=0, le=1)
    citation_validity_rate: float | None = Field(default=None, ge=0, le=1)
    abstention_rate: float | None = Field(default=None, ge=0, le=1)
    latency_mean_ms: float | None = Field(default=None, ge=0)
    latency_p95_ms: float | None = Field(default=None, ge=0)
    source: str = Field(min_length=1)


class FraudAssessmentResponse(StrictModel):
    claim_id: str
    risk_level: Literal["low", "medium", "high", "unknown"]
    score: float | None = Field(default=None, ge=0, le=1)
    signals: list[FraudSignal] = Field(default_factory=list)
    reason: str | None = None


class ReviewQueueItem(StrictModel):
    claim_id: str
    route: str
    reasons: list[str]
    fraud_signals: list[FraudSignal] = Field(default_factory=list)
    queued_at: datetime


class HumanDecisionRequest(StrictModel):
    reviewer_id: str = Field(min_length=1)
    reason: str = Field(min_length=1)
    decision: DecisionResult


class DocumentRequest(StrictModel):
    reviewer_id: str = Field(min_length=1)
    reason: str = Field(min_length=1)
    requested_documents: list[str] = Field(min_length=1)


class NotImplementedResponse(StrictModel):
    detail: str
