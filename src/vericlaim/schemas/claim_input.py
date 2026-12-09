"""Canonical claim input schemas unifying sample-claim and synthetic-dataset formats."""

from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, Field


class ErrorState(StrEnum):
    """Explicit failure/routing states required by ARCHITECTURE.md."""

    INVALID_INPUT = "invalid_input"
    LOW_QUALITY = "low_quality"
    EXTRACTION_FAILED = "extraction_failed"
    CITATION_INVALID = "citation_invalid"
    NEEDS_HUMAN_REVIEW = "needs_human_review"


class AttachmentRef(BaseModel):
    """Normalized reference to a claim attachment on disk."""

    declared_type: str = Field(default="unknown", description="Type hint declared in claim JSON.")
    path: Path = Field(description="Resolved path to the attachment file.")
    label: str | None = Field(default=None, description="Original relative path or filename.")


class IncidentInfo(BaseModel):
    """Normalized incident description and metadata."""

    date: str = Field(description="ISO YYYY-MM-DD incident date.")
    incident_type: str = Field(
        default="collision",
        description="e.g. collision, mechanical_failure",
    )
    location: str | None = None
    description: str = Field(default="")


class PolicyInfo(BaseModel):
    """Normalized insurance policy metadata."""

    policy_id: str
    product: str = Field(default="auto")
    effective_from: str | None = None
    effective_to: str | None = None
    coverage: list[str] = Field(default_factory=list)
    deductible_eur: float = Field(default=0.0, ge=0.0)


class ClaimBundle(BaseModel):
    """Canonical incoming claim package passed into the deterministic orchestrator."""

    claim_id: str
    domain: str = Field(default="auto")
    declared_at: str | None = None
    reported_by: str = Field(default="policyholder")
    estimated_amount_eur: float = Field(ge=0.0)
    incident: IncidentInfo
    policy: PolicyInfo | None = None
    attachments: list[AttachmentRef] = Field(default_factory=list)
    contract_path: Path | None = None
    source_dir: Path | None = None
