"""Contracts for the reasoning steps: fraud, consistency, coverage, final decision.

Data shapes only. The rules that fill them (fraud signals, consistency checks,
coverage rules, adjudication, citation validation) are later tasks.

``Decision`` is a superset of ``RESULTS_EXPECTATIONS.md``'s output:
``decision`` uses the repo labels (covered / not_covered / undetermined),
``outcome`` uses the organizer email's wording (covered / not_covered /
human_review), and ``route`` is automatic / human_review / fraud_review.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

from vericlaim.models.evidence import (
    EVIDENCE_ID_PATTERN,
    ConsistencyAssessment,
    ConsistencyStatus,
    FraudAssessment,
)

CLAUSE_ID_PATTERN = r"^C-\d{2}$"
CITATION_PATTERN = r"^(ev-[a-z0-9-]+|C-\d{2})$"

EvidenceId = Annotated[str, Field(pattern=EVIDENCE_ID_PATTERN)]
ClauseId = Annotated[str, Field(pattern=CLAUSE_ID_PATTERN)]
Citation = Annotated[str, Field(pattern=CITATION_PATTERN)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ErrorState(StrEnum):
    """The five minimal error states from ARCHITECTURE.md, verbatim."""

    INVALID_INPUT = "invalid_input"
    LOW_QUALITY = "low_quality"
    EXTRACTION_FAILED = "extraction_failed"
    CITATION_INVALID = "citation_invalid"
    NEEDS_HUMAN_REVIEW = "needs_human_review"


class FraudRisk(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    UNKNOWN = "unknown"  # required evidence missing: no band is assigned (clause C-03)


class FraudSignal(_Strict):
    """A named fraud indicator. A signal is never proof of fraud (clause C-04)."""

    name: str = Field(pattern=r"^[a-z0-9_]+$")
    description: str = Field(min_length=1)
    weight: float = Field(ge=0, le=1)
    evidence_ids: list[EvidenceId] = Field(min_length=1)


class FraudResult(_Strict):
    score: float = Field(ge=0, le=1)
    risk: FraudRisk
    signals: list[FraudSignal] = Field(default_factory=list)

    def to_store(self) -> FraudAssessment:
        """Project onto the official schema's ``fraud`` block (signals as text)."""
        return FraudAssessment(
            score=self.score,
            signals=[f"{s.name} (+{s.weight:g}): {s.description} [{', '.join(s.evidence_ids)}]" for s in self.signals],
        )


class IssueSeverity(StrEnum):
    MINOR = "minor"
    MATERIAL = "material"


class ConsistencyIssue(_Strict):
    """A conflict between facts. Both conflicting evidences stay in the store."""

    description: str = Field(min_length=1)
    evidence_ids: list[EvidenceId] = Field(min_length=1)
    severity: IssueSeverity


class ConsistencyResult(_Strict):
    status: ConsistencyStatus
    issues: list[ConsistencyIssue] = Field(default_factory=list)

    @model_validator(mode="after")
    def _status_matches_issues(self) -> ConsistencyResult:
        if self.status == ConsistencyStatus.CONSISTENT and self.issues:
            raise ValueError("status 'consistent' cannot carry issues")
        if self.status != ConsistencyStatus.CONSISTENT and not self.issues:
            raise ValueError(f"status '{self.status}' requires at least one issue")
        return self

    def to_store(self) -> ConsistencyAssessment:
        return ConsistencyAssessment(
            status=self.status,
            issues=[f"[{i.severity}] {i.description} [{', '.join(i.evidence_ids)}]" for i in self.issues],
        )


class CoverageResult(_Strict):
    """Contract check result. ``None`` means the fact could not be established."""

    policy_found: bool
    policy_active_on_incident_date: bool | None = None
    guarantee_present: bool | None = None
    exclusion_applies: bool = False
    applicable_clauses: list[ClauseId] = Field(default_factory=list)
    deductible_eur: float | None = Field(default=None, ge=0)
    evidence_ids: list[EvidenceId] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class CoverageDecision(StrEnum):
    COVERED = "covered"
    NOT_COVERED = "not_covered"
    UNDETERMINED = "undetermined"


class Outcome(StrEnum):
    COVERED = "covered"
    NOT_COVERED = "not_covered"
    HUMAN_REVIEW = "human_review"


class Route(StrEnum):
    AUTOMATIC = "automatic"
    HUMAN_REVIEW = "human_review"
    FRAUD_REVIEW = "fraud_review"


class ReviewReason(StrEnum):
    MISSING_EVIDENCE = "missing_evidence"
    FRAUD_SIGNALS = "fraud_signals"
    LOW_CONFIDENCE = "low_confidence"
    CONTRADICTION = "contradiction"
    INVALID_INPUT = "invalid_input"


class Decision(_Strict):
    """Final decision record for one claim.

    Citations are only format-checked here. Checking that each cited id exists
    in the EvidenceStore or the contract is the citation validator's job.
    """

    claim_id: str = Field(min_length=1)
    decision: CoverageDecision
    outcome: Outcome
    route: Route
    fraud_score: float = Field(ge=0, le=1)
    fraud_risk: FraudRisk
    fraud_signals: list[str] = Field(default_factory=list)
    eligible_amount_eur: float | None = Field(default=None, ge=0)
    citations: list[Citation] = Field(min_length=1)
    confidence: float = Field(ge=0, le=1)
    needs_human_review: bool
    review_reason: ReviewReason | None = None
    explanation: str = Field(min_length=1)
    error_states: list[ErrorState] = Field(default_factory=list)

    @model_validator(mode="after")
    def _coherent(self) -> Decision:
        if self.needs_human_review != (self.route != Route.AUTOMATIC):
            raise ValueError("needs_human_review must be true exactly when route is not 'automatic'")
        if self.needs_human_review and self.review_reason is None:
            raise ValueError("a decision routed to review needs a review_reason")
        if self.decision == CoverageDecision.UNDETERMINED and not self.needs_human_review:
            raise ValueError("an undetermined decision must be routed to review")
        expected = Outcome.HUMAN_REVIEW if self.needs_human_review else Outcome(self.decision.value)
        if self.outcome != expected:
            raise ValueError(f"outcome must be '{expected}' for this decision and route")
        if self.eligible_amount_eur is not None and self.decision != CoverageDecision.COVERED:
            raise ValueError("eligible_amount_eur is only set on a covered decision")
        return self
