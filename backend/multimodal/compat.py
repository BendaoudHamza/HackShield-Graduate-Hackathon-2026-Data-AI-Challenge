"""Shared models of the DeepVision integration contract v1.1.0 (owner: Douaa).

When `backend.evidence.models` exists (after merging Douaa's branch) the real
models are used. Until then, this module mirrors them field-for-field from
docs/multimodal/douaa-contract-1.1.0/openapi.json and INTEGRATION_CONTRACT.md.
tests/multimodal/test_contract_v1.py validates our outputs against that
OpenAPI document, so a drift is caught by the tests.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

try:  # pragma: no cover - exercised only once Douaa's branch is merged
    from backend.evidence.models import (  # type: ignore[import-not-found]
        AgentError,
        AgentInput,
        AgentMetrics,
        AgentResult,
        AttachmentRef,
        Evidence,
        EvidenceRelation,
    )

    USING_SHARED_MODELS = True
except ImportError:
    USING_SHARED_MODELS = False

    SourceType = Literal["form", "image", "pdf", "audio", "contract"]
    AgentStatus = Literal["success", "partial", "failure", "skipped"]
    PipelineErrorCode = Literal[
        "invalid_input",
        "low_quality",
        "extraction_failed",
        "citation_invalid",
        "needs_human_review",
        "timeout",
        "provider_unavailable",
        "internal_error",
    ]
    RelationType = Literal["supports", "contradicts", "derived_from", "applies_to", "raises_risk", "referenced_by"]

    class _Strict(BaseModel):
        model_config = ConfigDict(extra="forbid")

    class Evidence(_Strict):  # type: ignore[no-redef]
        evidence_id: str = Field(pattern=r"^ev-[a-z0-9-]+$")
        source_type: SourceType
        source_ref: str | None = Field(default=None, min_length=1)
        claim: str = Field(min_length=1)
        confidence: float = Field(ge=0.0, le=1.0)
        attributes: dict[str, Any] = Field(default_factory=dict)

    class EvidenceRelation(_Strict):  # type: ignore[no-redef]
        relation_id: str = Field(pattern=r"^rel-[a-z0-9-]+$")
        source_id: str = Field(min_length=1)
        target_id: str = Field(min_length=1)
        relation_type: RelationType
        confidence: float = Field(default=1.0, ge=0.0, le=1.0)
        explanation: str = Field(min_length=1)
        attributes: dict[str, Any] = Field(default_factory=dict)

    class AgentError(_Strict):  # type: ignore[no-redef]
        code: PipelineErrorCode
        message: str = Field(min_length=1)
        retryable: bool = False
        details: dict[str, Any] = Field(default_factory=dict)

    class AgentMetrics(_Strict):  # type: ignore[no-redef]
        latency_ms: float = Field(ge=0.0)
        attempts: int = Field(default=1, ge=1)
        model: str | None = None
        prompt_tokens: int | None = Field(default=None, ge=0)
        completion_tokens: int | None = Field(default=None, ge=0)
        estimated_cost_usd: float | None = Field(default=None, ge=0.0)

    class AgentResult(_Strict):  # type: ignore[no-redef]
        agent_name: str = Field(min_length=1)
        claim_id: str = Field(min_length=1)
        status: AgentStatus
        evidences: list[Evidence] = Field(default_factory=list)
        relations: list[EvidenceRelation] = Field(default_factory=list)
        errors: list[AgentError] = Field(default_factory=list)
        metrics: AgentMetrics

    class AttachmentRef(_Strict):  # type: ignore[no-redef]
        attachment_id: str
        media_type: str
        path: str  # backend-internal; never displayed nor forwarded to the arbiter
        filename: str | None = None
        content_type: str | None = None
        size_bytes: int | None = None
        sha256: str | None = None
        source_ref_base: str | None = None

    class AgentInput(_Strict):  # type: ignore[no-redef]
        claim_id: str
        domain: str = Field(min_length=1)
        form_data: dict[str, Any] = Field(default_factory=dict)
        attachments: list[AttachmentRef] = Field(default_factory=list)
        run_id: str | None = Field(default=None, pattern=r"^run-[a-z0-9-]+$")


__all__ = [
    "AgentError",
    "AgentInput",
    "AgentMetrics",
    "AgentResult",
    "AttachmentRef",
    "Evidence",
    "EvidenceRelation",
    "USING_SHARED_MODELS",
]
