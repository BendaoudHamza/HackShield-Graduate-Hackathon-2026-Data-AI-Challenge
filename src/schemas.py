"""Pydantic models for validating VeriClaim EvidenceStore output."""

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

SourceType = Literal["form", "image", "pdf", "audio", "contract"]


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
    location: str | None = None
    description: str
    estimated_amount_eur: float = Field(ge=0)


class Policy(BaseModel):
    """Policy details included with the claim."""

    model_config = ConfigDict(extra="allow")

    policy_id: str
    coverage: str | list[str]
    deductible_eur: float = Field(ge=0)


class Claim(BaseModel):
    """Validated structure of the incoming automobile claim manifest."""

    model_config = ConfigDict(extra="allow")

    claim_id: str
    domain: Literal["auto"]
    declared_at: datetime | None = None
    incident: Incident
    policy: Policy
    attachments: list[ClaimAttachment]


# ----- Evidence File Schema -----
class Evidence(BaseModel):
    """A claim or finding extracted from one source."""

    model_config = ConfigDict(extra="allow")

    evidence_id: str = Field(pattern=r"^ev-[a-z0-9-]+$", strict=True)
    source_type: SourceType
    source_ref: str = Field(default=None, strict=True)
    claim: str = Field(strict=True)
    confidence: float = Field(ge=0, le=1, strict=True)
    attributes: dict[str, Any] = Field(default_factory=dict, strict=True)


class FraudAssessment(BaseModel):
    """Explainable fraud-risk score and associated signals."""

    model_config = ConfigDict(extra="allow")

    score: float = Field(ge=0, le=1, strict=True)
    signals: list[str]


class ConsistencyCheck(BaseModel):
    """Consistency status and any issues detected in the claim."""

    model_config = ConfigDict(extra="allow")

    status: Literal["consistent", "ambiguous", "inconsistent"]
    issues: list[str]


class AggregatorAssessment(BaseModel):
    """Only the model-generated fraud and consistency assessments."""

    model_config = ConfigDict(extra="forbid")

    fraud: FraudAssessment
    consistency: ConsistencyCheck


class EvidenceStore(BaseModel):
    """Validated, structured evidence used to support a claim decision."""

    model_config = ConfigDict(extra="allow")

    claim_id: str = Field(strict=True)
    domain: Literal["auto"]
    evidences: list[Evidence] = Field(strict=True)
    fraud: FraudAssessment
    consistency: ConsistencyCheck


class ClaimDecision(BaseModel):
    """Final coverage and routing decision produced from an EvidenceStore."""

    model_config = ConfigDict(extra="forbid")

    claim_id: str
    coverage_decision: Literal["covered", "not_covered", "undetermined"]
    route: Literal["automatic", "fraud_review", "human_review"]
    fraud_risk: Literal["low", "medium", "high", "unknown"]
    required_citations: list[str]
    confidence: float = Field(ge=0, le=1, strict=True)
    needs_human_review: bool
    explanation: str = Field(min_length=1)

    @model_validator(mode="after")
    def review_flag_matches_route(self) -> "ClaimDecision":
        expected = self.route != "automatic"
        if self.needs_human_review != expected:
            raise ValueError(
                "needs_human_review must be true for review routes and false "
                "for automatic routing."
            )
        return self


# ----- Analyzer Evidence Candidate -----
class EvidenceCandidate(BaseModel):
    """Evidence returned by a modality analyzer before source validation."""

    model_config = ConfigDict(extra="forbid")

    evidence_id: str = Field(pattern=r"^ev-[a-z0-9]+(?:-[a-z0-9]+)+$")
    source_type: SourceType
    source_ref: str = Field(min_length=1)
    claim: str = Field(min_length=1)
    confidence: float = Field(ge=0, le=1)
    attributes: dict[str, Any] = Field(default_factory=dict)
