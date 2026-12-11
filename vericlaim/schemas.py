"""Typed schemas shared by every VeriClaim module (BUILD_GUIDE S2).

Everything that flows between intake, agents, arbiter, validator and
orchestrator is defined here, once.

Design notes
------------
* ``EvidenceStore`` serializes to a superset of the organizer contract
  (``contracts/evidence-store.schema.json``): the required fields are
  identical, extra fields (``errors``, ``clause_ids``, ``signal_details``,
  ``risk_level`` ...) are additive.
* Fail-safe defaults: a store that has not been scored yet reports fraud risk
  ``unknown`` and consistency ``ambiguous`` (both lead to human review),
  never an optimistic "low" / "consistent".
* ``Decision`` citations are plain strings on purpose: the citation validator
  (S3b) is the single gatekeeper that decides whether an id is traceable, so
  an invented id produces a ``citation_invalid`` violation, not a crash.
* Evidence never carries raw text or local file paths: ``source_ref`` is a
  pointer string and ``attributes`` is screened for obvious path leaks.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Sequence
from enum import Enum
from pathlib import PurePosixPath
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    computed_field,
    field_validator,
    model_validator,
)

__all__ = [
    "FRAUD_HIGH_THRESHOLD",
    "FRAUD_MEDIUM_THRESHOLD",
    "Attachment",
    "Claim",
    "Clause",
    "Conclusion",
    "Consistency",
    "ConsistencyIssue",
    "Decision",
    "DuplicateEvidenceError",
    "ErrorRecord",
    "ErrorState",
    "Evidence",
    "EvidenceStore",
    "ExtractionError",
    "FraudAssessment",
    "Incident",
    "IntakeError",
    "PolicyInfo",
    "Signal",
    "risk_level_from_score",
]

# --------------------------------------------------------------------------- #
# Constants and reusable types
# --------------------------------------------------------------------------- #

#: Fraud risk thresholds. ``score < MEDIUM`` -> low, ``MEDIUM <= score < HIGH``
#: -> medium, ``score >= HIGH`` -> high. Single source of truth (see S6b / S11).
FRAUD_MEDIUM_THRESHOLD: float = 0.30
FRAUD_HIGH_THRESHOLD: float = 0.60

EVIDENCE_ID_PATTERN = r"^ev-[a-z0-9-]+$"
CLAUSE_ID_PATTERN = r"^C-\d{2,}$"

EvidenceId = Annotated[str, StringConstraints(pattern=EVIDENCE_ID_PATTERN)]
ClauseId = Annotated[str, StringConstraints(pattern=CLAUSE_ID_PATTERN)]
UnitFloat = Annotated[float, Field(ge=0.0, le=1.0, allow_inf_nan=False)]
NonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]

SourceType = Literal["form", "image", "pdf", "audio", "contract"]
RiskLevel = Literal["low", "medium", "high", "unknown"]
ConsistencyStatus = Literal["consistent", "ambiguous", "inconsistent"]
DecisionValue = Literal["covered", "not_covered", "undetermined"]
Route = Literal["automatic", "human_review", "fraud_review"]
IncidentType = Literal["collision", "mechanical_failure"]
AttachmentKind = Literal["image", "document"]


class ErrorState(str, Enum):
    """Explicit failure modes. Every failure ends in one of these, never silence."""

    invalid_input = "invalid_input"
    low_quality = "low_quality"
    extraction_failed = "extraction_failed"
    citation_invalid = "citation_invalid"
    needs_human_review = "needs_human_review"


# --------------------------------------------------------------------------- #
# Exceptions
# --------------------------------------------------------------------------- #


class IntakeError(Exception):
    """Claim file unreadable or invalid. The orchestrator maps it to ``invalid_input``."""

    state: ErrorState = ErrorState.invalid_input

    def __init__(self, problems: str | Sequence[str]) -> None:
        self.problems: list[str] = [problems] if isinstance(problems, str) else list(problems)
        super().__init__("; ".join(self.problems) or "invalid input")


class ExtractionError(Exception):
    """A specialist agent could not read its raw input.

    ``state`` lets the agent say *how* it failed (``extraction_failed`` by
    default, ``low_quality`` for unreadable/garbage content).
    """

    def __init__(
        self,
        message: str,
        *,
        state: ErrorState = ErrorState.extraction_failed,
        where: str = "",
    ) -> None:
        self.state = state
        self.where = where
        super().__init__(message)


class DuplicateEvidenceError(ValueError):
    """Raised when an evidence id is added to a store twice."""


# --------------------------------------------------------------------------- #
# Evidence
# --------------------------------------------------------------------------- #

_DRIVE_PATH = re.compile(r"^[A-Za-z]:[\\/]")
_FORBIDDEN_ATTRIBUTE_KEYS = frozenset({"path", "file_path", "filepath", "local_path", "raw_text"})
_SOURCE_REF_MAX_LEN = 200


def _looks_like_local_path(value: str) -> bool:
    return value.startswith(("/", "~", "\\")) or bool(_DRIVE_PATH.match(value))


class Evidence(BaseModel):
    """One structured fact extracted from one raw source."""

    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

    evidence_id: EvidenceId
    source_type: SourceType
    #: Pointer only, e.g. ``claim.json#/incident/date``. Never raw text or a local path.
    source_ref: str = ""
    #: Human-readable sentence stating the fact.
    claim: NonEmptyStr
    confidence: UnitFloat
    #: Typed values for downstream logic, e.g. ``{"amount_eur": 1850}``.
    attributes: dict[str, Any] = Field(default_factory=dict)

    @field_validator("source_ref")
    @classmethod
    def _source_ref_is_a_pointer(cls, v: str) -> str:
        if v == "":
            return v
        if len(v) > _SOURCE_REF_MAX_LEN:
            raise ValueError(f"source_ref longer than {_SOURCE_REF_MAX_LEN} chars (raw text?)")
        if any(ord(ch) < 32 for ch in v):
            raise ValueError("source_ref must be a single-line pointer")
        if "\\" in v:
            raise ValueError("source_ref must not contain backslashes (local path?)")
        if _looks_like_local_path(v):
            raise ValueError("source_ref must not be a local path")
        file_part = v.split("#", 1)[0]
        if "/" in file_part:
            raise ValueError("source_ref must name a file or object, not a path")
        return v

    @field_validator("attributes")
    @classmethod
    def _attributes_carry_no_paths(cls, v: dict[str, Any]) -> dict[str, Any]:
        for key, value in v.items():
            if key.lower() in _FORBIDDEN_ATTRIBUTE_KEYS:
                raise ValueError(f"attribute key {key!r} is reserved: no paths or raw text in evidence")
            if isinstance(value, str) and _looks_like_local_path(value):
                raise ValueError(f"attribute {key!r} looks like a local path")
        return v


# --------------------------------------------------------------------------- #
# Fraud, consistency, errors
# --------------------------------------------------------------------------- #


def risk_level_from_score(score: float, *, insufficient_evidence: bool = False) -> RiskLevel:
    """Derive the risk level from a 0..1 score using the shared thresholds."""
    if insufficient_evidence:
        return "unknown"
    if score < FRAUD_MEDIUM_THRESHOLD:
        return "low"
    if score < FRAUD_HIGH_THRESHOLD:
        return "medium"
    return "high"


class Signal(BaseModel):
    """One explainable fraud signal. A hint for a human, never a verdict."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    code: NonEmptyStr
    weight: UnitFloat
    evidence_ids: list[EvidenceId] = Field(default_factory=list)
    #: True when the signal is kept for transparency but must not move the risk
    #: (e.g. claim already excluded by the contract).
    informational: bool = False
    reason: str = ""


class FraudAssessment(BaseModel):
    """Fraud score plus signals.

    ``risk_level`` is *derived*, never stored independently: thresholds on
    ``score``, or ``unknown`` when ``evidence_insufficient`` is set (missing
    evidence is not a fraud signal, see case CLM-SYN-002).
    """

    model_config = ConfigDict(extra="forbid")

    score: UnitFloat = 0.0
    #: Plain strings, kept so the output matches the organizer schema.
    signals: list[str] = Field(default_factory=list)
    signal_details: list[Signal] = Field(default_factory=list)
    evidence_insufficient: bool = False

    @computed_field  # type: ignore[prop-decorator]
    @property
    def risk_level(self) -> RiskLevel:
        return risk_level_from_score(self.score, insufficient_evidence=self.evidence_insufficient)

    @model_validator(mode="before")
    @classmethod
    def _accept_serialized_risk_level(cls, data: Any) -> Any:
        """Allow our own JSON (which includes ``risk_level``) to be read back,
        but reject a value that contradicts the score."""
        if not isinstance(data, dict) or "risk_level" not in data:
            return data
        data = dict(data)
        given = data.pop("risk_level")
        if given == "unknown":
            data["evidence_insufficient"] = True
            return data
        score = data.get("score", 0.0)
        if isinstance(score, bool) or not isinstance(score, (int, float)) or not 0.0 <= score <= 1.0:
            return data  # field validation will report the bad score
        expected = risk_level_from_score(
            float(score), insufficient_evidence=bool(data.get("evidence_insufficient", False))
        )
        if given != expected:
            raise ValueError(f"risk_level {given!r} contradicts score {score} (expected {expected!r})")
        return data


class ConsistencyIssue(BaseModel):
    """Detail behind one entry of ``Consistency.issues``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    category: Literal["contradiction", "completeness", "quality", "coverage"]
    severity: Literal["major", "minor"]
    message: NonEmptyStr
    evidence_ids: list[EvidenceId] = Field(default_factory=list)


class Consistency(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ConsistencyStatus
    issues: list[str] = Field(default_factory=list)
    details: list[ConsistencyIssue] = Field(default_factory=list)

    @model_validator(mode="after")
    def _consistent_means_no_issues(self) -> Consistency:
        if self.status == "consistent" and (self.issues or self.details):
            raise ValueError("status 'consistent' cannot carry issues")
        return self


class ErrorRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    state: ErrorState
    where: NonEmptyStr
    message: str


# --------------------------------------------------------------------------- #
# Contract clauses
# --------------------------------------------------------------------------- #


class Clause(BaseModel):
    """One contract clause (``C-01``..). Clause ids are not evidence ids."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    clause_id: ClauseId
    title: NonEmptyStr
    text: NonEmptyStr


# --------------------------------------------------------------------------- #
# EvidenceStore
# --------------------------------------------------------------------------- #


def _unassessed_fraud() -> FraudAssessment:
    return FraudAssessment(evidence_insufficient=True)


def _unaudited_consistency() -> Consistency:
    return Consistency(status="ambiguous")


class EvidenceStore(BaseModel):
    """The only thing the blind arbiter sees (together with the clauses)."""

    model_config = ConfigDict(extra="forbid")

    claim_id: NonEmptyStr
    domain: Literal["auto"] = "auto"
    evidences: list[Evidence] = Field(default_factory=list)
    #: Defaults to "unknown" until the fraud aggregator has run.
    fraud: FraudAssessment = Field(default_factory=_unassessed_fraud)
    #: Defaults to "ambiguous" until the consistency check has run.
    consistency: Consistency = Field(default_factory=_unaudited_consistency)
    errors: list[ErrorRecord] = Field(default_factory=list)
    #: Clauses judged applicable to this claim (set by the contract agent).
    clause_ids: list[ClauseId] = Field(default_factory=list)

    @model_validator(mode="after")
    def _evidence_ids_unique(self) -> EvidenceStore:
        seen: set[str] = set()
        for ev in self.evidences:
            if ev.evidence_id in seen:
                raise ValueError(f"duplicate evidence_id {ev.evidence_id!r}")
            seen.add(ev.evidence_id)
        return self

    def add(self, ev: Evidence) -> None:
        """Append evidence; a duplicate ``evidence_id`` is rejected."""
        if ev.evidence_id in self.ids():
            raise DuplicateEvidenceError(f"duplicate evidence_id {ev.evidence_id!r}")
        self.evidences.append(ev)

    def get(self, evidence_id: str) -> Evidence | None:
        for ev in self.evidences:
            if ev.evidence_id == evidence_id:
                return ev
        return None

    def ids(self) -> set[str]:
        return {ev.evidence_id for ev in self.evidences}

    def by_prefix(self, prefix: str) -> list[Evidence]:
        """Evidence whose id starts with ``prefix`` (e.g. ``"ev-pdf-"``), in insertion order."""
        return [ev for ev in self.evidences if ev.evidence_id.startswith(prefix)]

    def add_error(self, state: ErrorState | str, where: str, message: str) -> ErrorRecord:
        record = ErrorRecord(state=ErrorState(state), where=where, message=message)
        self.errors.append(record)
        return record


# --------------------------------------------------------------------------- #
# Decision
# --------------------------------------------------------------------------- #


class Conclusion(BaseModel):
    """One step of the arbiter's reasoning, with the ids that support it.

    ``kind`` is a free label (``covered``, ``not_covered``, ``missing_evidence``,
    ``fraud_review`` ...); the support rules per kind live in the validator.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: NonEmptyStr
    statement: NonEmptyStr
    citations: list[str] = Field(default_factory=list)


class Decision(BaseModel):
    """Required output (RESULTS_EXPECTATIONS, BUILD_GUIDE 1.6)."""

    model_config = ConfigDict(extra="forbid")

    claim_id: NonEmptyStr
    decision: DecisionValue
    route: Route
    fraud_score: UnitFloat = 0.0
    fraud_signals: list[str] = Field(default_factory=list)
    eligible_amount_eur: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    #: Evidence ids (``ev-...``) and clause ids (``C-0x``). Checked by the validator.
    citations: list[str] = Field(default_factory=list)
    confidence: UnitFloat
    needs_human_review: bool
    explanation: str
    reasoning: list[Conclusion] = Field(default_factory=list)
    error_states: list[ErrorState] = Field(default_factory=list)

    def all_citations(self) -> set[str]:
        """Every id cited anywhere in the decision (top level and reasoning)."""
        cited = set(self.citations)
        for conclusion in self.reasoning:
            cited.update(conclusion.citations)
        return cited


# --------------------------------------------------------------------------- #
# Normalized intake models
# --------------------------------------------------------------------------- #


class Attachment(BaseModel):
    """An attachment as declared in the claim, with its type derived from the extension."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    type: AttachmentKind
    #: Path as declared in the claim file (relative to the claim file's folder).
    path: NonEmptyStr
    #: False when the file is absent: a gap for S4 to report, not invalid input.
    exists: bool

    @property
    def name(self) -> str:
        """File name only, safe to use in ``source_ref``."""
        return PurePosixPath(self.path.replace("\\", "/")).name


class Incident(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    date: dt.date
    type: IncidentType | None = None
    description: str = ""


class PolicyInfo(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    policy_id: NonEmptyStr
    product: str | None = None
    effective_from: dt.date | None = None
    effective_to: dt.date | None = None
    coverage: list[str] = Field(default_factory=list)
    deductible_eur: float | None = Field(default=None, ge=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def _period_is_ordered(self) -> PolicyInfo:
        if self.effective_from and self.effective_to and self.effective_from > self.effective_to:
            raise ValueError("effective_from is after effective_to")
        return self


class Claim(BaseModel):
    """One claim, normalized from either input format (BUILD_GUIDE 1.1)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    claim_id: NonEmptyStr
    policy_id: NonEmptyStr
    incident: Incident
    declared_amount_eur: float = Field(gt=0, allow_inf_nan=False)
    attachments: list[Attachment] = Field(default_factory=list)
    policy: PolicyInfo | None = None
    declared_at: dt.datetime | None = None

    @model_validator(mode="after")
    def _policy_matches_policy_id(self) -> Claim:
        if self.policy is not None and self.policy.policy_id != self.policy_id:
            raise ValueError(
                f"policy.policy_id {self.policy.policy_id!r} != policy_id {self.policy_id!r}"
            )
        return self