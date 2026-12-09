"""Pydantic models for validating VeriClaim EvidenceStore output."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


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