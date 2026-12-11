"""Strict Pydantic v2 request/response contracts for the VeriClaim HTTP API.

These models wrap existing backend contracts (such as ``ClaimPipelineResult`` and
``PolicyCatalogEntry``) without modifying any shared/frozen domain schema or
duplicating business logic.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from vericlaim.orchestration.llm_config import LLMExecutionMode
from vericlaim.orchestration.pipeline import EarlyExitMode
from vericlaim.policy.models import ClauseId, DeclaredCoverage
from vericlaim.schemas.claim import AttachmentType, NonNegativeAmount
from vericlaim.schemas.evidence import NonEmptyStr

RunStatus = Literal["pending", "running", "completed", "failed"]
RunSourceKind = Literal["synthetic_fixture", "sample_fixture", "submitted"]


class APIErrorResponse(BaseModel):
    """Consistent, sanitized JSON error envelope returned for all API failures."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    error_code: NonEmptyStr
    message: NonEmptyStr
    source_ref: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class RunExecutionOptions(BaseModel):
    """Explicit per-run execution options. Never accepts API keys or secrets."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    llm_mode: LLMExecutionMode = "deterministic"
    early_exit_mode: EarlyExitMode = "shadow"
    shadow_evidence_agent: bool = False
    max_tool_rounds: int = Field(default=5, ge=1, le=10)


class RunExecutionMetadata(BaseModel):
    """Credential-free execution metadata recorded alongside a run."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    llm_mode: LLMExecutionMode
    llm_model: str | None = None
    early_exit_mode: EarlyExitMode
    shadow_evidence_agent: bool
    source_kind: RunSourceKind


class ClaimSummary(BaseModel):
    """Safe frontend summary of the submitted or fixture NormalizedClaim."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    claim_id: NonEmptyStr
    policy_id: NonEmptyStr
    incident_date: date
    incident_type: str | None = None
    location: str | None = None
    description: NonEmptyStr
    declared_amount_eur: NonNegativeAmount
    declared_at: datetime | None = None
    reported_by: str | None = None
    attachment_count: int = Field(ge=0)


class AttachmentPublicMetadata(BaseModel):
    """Public metadata for one run attachment using a server-generated ID (no host paths)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    attachment_id: NonEmptyStr
    display_name: NonEmptyStr
    attachment_type: AttachmentType
    extension: str
    size_bytes: int | None = Field(default=None, ge=0)
    exists: bool
    preview_url: str | None = None
    preview_content_type: str | None = None


class ClaimRunRecord(BaseModel):
    """Tracked asynchronous execution record wrapping ClaimPipelineResult without mutating it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    run_id: NonEmptyStr
    created_at: datetime
    updated_at: datetime
    status: RunStatus
    claim_id: NonEmptyStr
    claim_summary: ClaimSummary
    execution_metadata: RunExecutionMetadata
    attachments: list[AttachmentPublicMetadata] = Field(default_factory=list)
    result: dict[str, Any] | None = None
    error: APIErrorResponse | None = None


class RunListResponse(BaseModel):
    """Paginated/bounded list of stored in-memory claim runs."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    runs: list[ClaimRunRecord]
    total: int = Field(ge=0)
    limit: int = Field(ge=1)
    offset: int = Field(ge=0)


class DashboardSummaryResponse(BaseModel):
    """Aggregated metrics across currently stored in-memory runs."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    total_runs: int = Field(ge=0)
    status_counts: dict[str, int] = Field(default_factory=dict)
    coverage_counts: dict[str, int] = Field(default_factory=dict)
    fraud_risk_counts: dict[str, int] = Field(default_factory=dict)
    route_counts: dict[str, int] = Field(default_factory=dict)
    human_review_count: int = Field(ge=0)
    early_exit_used_count: int = Field(ge=0)


class SystemStatusResponse(BaseModel):
    """Credential-free system and execution-mode capability report."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    api_version: NonEmptyStr
    live_llm_available: bool
    configured_model: str | None = None
    configured_base_url: str | None = None
    available_llm_modes: tuple[LLMExecutionMode, ...] = ("deterministic", "live")
    default_llm_mode: Literal["deterministic"] = "deterministic"
    available_early_exit_modes: tuple[EarlyExitMode, ...] = ("disabled", "shadow", "enabled")
    default_early_exit_mode: Literal["shadow"] = "shadow"
    shadow_evidence_agent_available: bool = True
    default_shadow_evidence_agent: bool = False
    persistence_mode: Literal["in_memory_ephemeral"] = "in_memory_ephemeral"
    max_upload_bytes: int = Field(ge=1)
    allowed_upload_extensions: tuple[str, ...]


class PolicyCatalogItemResponse(BaseModel):
    """Single policy schedule entry from PolicyCatalogue for frontend selection/display."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    policy_id: NonEmptyStr
    product: str | None = None
    source_policy_version: str | None = None
    effective_from: date | None = None
    effective_to: date | None = None
    declared_coverages: list[DeclaredCoverage]
    deductible_eur: NonNegativeAmount
    source_ref: NonEmptyStr


class PolicyListResponse(BaseModel):
    """Policy catalogue listing exposed from PolicyCatalogue without duplicating parsing."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    catalogue_revision: NonEmptyStr
    policy_source_ref: NonEmptyStr
    contract_source_ref: NonEmptyStr
    available_clause_ids: list[ClauseId]
    policies: list[PolicyCatalogItemResponse]


class FixtureClaimSummary(BaseModel):
    """Public metadata for an official synthetic or sample claim fixture."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    claim_id: NonEmptyStr
    fixture_kind: Literal["synthetic_dataset", "sample_claim"]
    policy_id: NonEmptyStr
    incident_date: date
    incident_type: str | None = None
    location: str | None = None
    description: NonEmptyStr
    declared_amount_eur: NonNegativeAmount
    attachment_names: list[str] = Field(default_factory=list)


class FixtureListResponse(BaseModel):
    """Available built-in synthetic and sample claim fixtures."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    fixtures: list[FixtureClaimSummary]
    total: int = Field(ge=0)


class InlinePolicySubmission(BaseModel):
    """Optional inline policy details when submitting a claim with a non-catalogue policy."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    product: str | None = None
    effective_from: date | None = None
    effective_to: date | None = None
    coverages: list[NonEmptyStr] = Field(min_length=1)
    deductible_eur: NonNegativeAmount = 0.0


class ClaimSubmissionPayload(BaseModel):
    """Validated JSON claim payload accepted by POST /api/runs/submit."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    claim_id: NonEmptyStr | None = None
    policy_id: NonEmptyStr
    incident_date: date
    incident_type: str | None = None
    location: str | None = None
    description: NonEmptyStr
    declared_amount_eur: NonNegativeAmount
    declared_at: datetime | None = None
    reported_by: str | None = "policyholder"
    inline_policy: InlinePolicySubmission | None = None
