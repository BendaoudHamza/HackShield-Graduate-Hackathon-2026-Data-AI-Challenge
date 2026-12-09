"""Pydantic models shared across the VeriClaim pipeline.

`Evidence` and `EvidenceStore` mirror contracts/evidence-store.schema.json; the JSON
Schema stays the authoritative contract and is checked again in `vericlaim.evidence`.
"""

import re
from datetime import date, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

EVIDENCE_ID_PATTERN = r"^ev-[a-z0-9-]+$"

AttachmentKind = Literal["image", "document", "audio", "unknown"]
SourceType = Literal["form", "image", "pdf", "audio", "contract"]
ConsistencyStatus = Literal["consistent", "ambiguous", "inconsistent"]


class ErrorState(StrEnum):
    """Minimal error states from ARCHITECTURE.md."""

    INVALID_INPUT = "invalid_input"
    LOW_QUALITY = "low_quality"
    EXTRACTION_FAILED = "extraction_failed"
    CITATION_INVALID = "citation_invalid"
    NEEDS_HUMAN_REVIEW = "needs_human_review"


class StageError(BaseModel):
    """An error state raised by a pipeline stage, with a human-readable detail."""

    state: ErrorState
    detail: str
    source: str | None = None


class Attachment(BaseModel):
    """A file attached to a claim, resolved and checked at intake."""

    kind: AttachmentKind
    path: Path
    exists: bool
    readable: bool
    issue: str | None = None


class Policy(BaseModel):
    """An insurance policy; coverage keys are normalized (e.g. `collision_damage`)."""

    policy_id: str = Field(min_length=1)
    product: str | None = None
    effective_from: date | None = None
    effective_to: date | None = None
    coverage: list[str] = Field(default_factory=list)
    deductible_eur: float = Field(ge=0)


class ClaimInput(BaseModel):
    """A claim normalized from input format A (sample claim) or B (synthetic dataset)."""

    claim_id: str = Field(min_length=1)
    domain: Literal["auto"] = "auto"
    declared_at: datetime | None = None
    incident_date: date
    incident_type: str | None = None
    description: str = ""
    location: str | None = None
    declared_amount_eur: float | None = Field(default=None, ge=0)
    policy: Policy | None = None
    attachments: list[Attachment] = Field(default_factory=list)
    reported_by: str | None = None
    source_format: Literal["A", "B"]
    source_file: str | None = None


class Evidence(BaseModel):
    """One structured finding written to the EvidenceStore."""

    model_config = ConfigDict(extra="forbid")

    evidence_id: str = Field(pattern=EVIDENCE_ID_PATTERN)
    source_type: SourceType
    source_ref: str | None = None
    claim: str
    confidence: float = Field(ge=0, le=1)
    attributes: dict[str, Any] = Field(default_factory=dict)


class FraudAssessment(BaseModel):
    """Fraud risk score in [0, 1] with explainable signals."""

    score: float = Field(ge=0, le=1)
    signals: list[str] = Field(default_factory=list)


class Consistency(BaseModel):
    """Cross-source consistency verdict."""

    status: ConsistencyStatus
    issues: list[str] = Field(default_factory=list)


class EvidenceStore(BaseModel):
    """The only input the arbiter is allowed to read.

    `errors` is an extension of the official schema (which allows extra top-level keys):
    it carries the pipeline error states so the blind arbiter can see them.
    """

    claim_id: str
    domain: Literal["auto"] = "auto"
    evidences: list[Evidence]
    fraud: FraudAssessment
    consistency: Consistency
    errors: list[StageError] = Field(default_factory=list)

    def get(self, evidence_id: str) -> Evidence | None:
        """Return the evidence with this id, or None."""
        return next((e for e in self.evidences if e.evidence_id == evidence_id), None)

    def ids(self) -> set[str]:
        """Return the set of evidence ids in the store."""
        return {e.evidence_id for e in self.evidences}


class Clause(BaseModel, frozen=True):
    """One contract clause."""

    clause_id: str
    title: str
    text: str

    def summary(self) -> str:
        """First sentence of the clause text, without markdown backticks."""
        first = re.split(r"(?<=\.)\s", self.text.strip(), maxsplit=1)[0]
        return first.replace("`", "")


DecisionValue = Literal["covered", "not_covered", "undetermined"]
Route = Literal["automatic", "human_review", "fraud_review"]
FraudRisk = Literal["low", "medium", "high", "unknown"]


class FraudSignal(BaseModel):
    """One weighted fraud-risk indicator (a risk indicator, never proof)."""

    name: str
    weight: float = Field(ge=0, le=1)
    evidence_ids: list[str] = Field(default_factory=list)
    description: str


class Decision(BaseModel):
    """Final decision for a claim. `coverage_decision` mirrors `decision` (expected-results.json name)."""

    claim_id: str
    decision: DecisionValue
    coverage_decision: DecisionValue | None = None
    route: Route
    fraud_score: float = Field(ge=0, le=1)
    fraud_risk: FraudRisk
    fraud_signals: list[FraudSignal] = Field(default_factory=list)
    eligible_amount_eur: float | None = None
    citations: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)
    needs_human_review: bool
    explanation: str
    rule_fired: str
    error_states: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _sync(self) -> "Decision":
        self.coverage_decision = self.decision
        self.needs_human_review = self.route != "automatic"
        return self
