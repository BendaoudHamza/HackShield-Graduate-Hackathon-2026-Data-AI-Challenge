"""Pydantic models for validating VeriClaim EvidenceStore output."""

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


# ----- Claim File Schema -----
class ClaimAttachment(BaseModel):
    """A file attached to an automobile claim."""

    model_config = ConfigDict(extra="allow")

    type: Literal["form", "image", "pdf", "audio"]
    path: str = Field(min_length=1)


class Incident(BaseModel):
    """The claimant's description of the reported incident."""

    model_config = ConfigDict(extra="allow")

    date: date
    location: str
    description: str
    estimated_amount_eur: float = Field(ge=0)


class Policy(BaseModel):
    """Policy details included with the claim."""

    model_config = ConfigDict(extra="allow")

    policy_id: str
    coverage: str
    deductible_eur: float = Field(ge=0)


class Claim(BaseModel):
    """Validated structure of the incoming automobile claim manifest."""

    model_config = ConfigDict(extra="allow")

    claim_id: str
    domain: Literal["auto"]
    declared_at: datetime
    incident: Incident
    policy: Policy
    attachments: list[ClaimAttachment]


# ----- Evidence File Schema -----
class Evidence(BaseModel):
    """A claim or finding extracted from one source."""

    model_config = ConfigDict(extra="allow")

    evidence_id: str = Field(pattern=r"^ev-[a-z0-9-]+$")
    source_type: Literal["form", "image", "pdf", "audio", "contract"]
    source_ref: str | None = None
    claim: str
    confidence: float = Field(ge=0, le=1)
    attributes: dict[str, Any] | None = None


class FraudAssessment(BaseModel):
    """Explainable fraud-risk score and associated signals."""

    model_config = ConfigDict(extra="allow")

    score: float = Field(ge=0, le=1)
    signals: list[str]


class ConsistencyCheck(BaseModel):
    """Consistency status and any issues detected in the claim."""

    model_config = ConfigDict(extra="allow")

    status: Literal["consistent", "ambiguous", "inconsistent"]
    issues: list[str]


class EvidenceStore(BaseModel):
    """Validated, structured evidence used to support a claim decision."""

    model_config = ConfigDict(extra="allow")

    claim_id: str
    domain: Literal["auto"]
    evidences: list[Evidence]
    fraud: FraudAssessment
    consistency: ConsistencyCheck
