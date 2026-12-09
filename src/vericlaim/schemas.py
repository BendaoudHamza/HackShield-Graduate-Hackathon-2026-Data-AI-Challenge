"""Pydantic schemas aligned with contracts/evidence-store.schema.json and RESULTS_EXPECTATIONS.md."""

from __future__ import annotations

from datetime import date
from enum import Enum
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints, field_validator, model_serializer, model_validator


def iso_date(value: str) -> str:
    if date.fromisoformat(value).isoformat() != value:
        raise ValueError("Use YYYY-MM-DD")
    return value


def reject_boolean(value: Any) -> Any:
    if isinstance(value, bool):
        raise ValueError("Expected a monetary amount")
    return value


Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
IsoDate = Annotated[str, AfterValidator(iso_date)]
Money = Annotated[float, BeforeValidator(reject_boolean), Field(ge=0, allow_inf_nan=False)]


class IncidentInput(BaseModel):
    date: IsoDate
    type: Text
    description: Text
    estimated_amount_eur: Money | None = None


class AttachmentInput(BaseModel):
    path: Text
    type: Text | None = None


class ClaimInput(BaseModel):
    claim_id: Text
    policy_id: Text | None = None
    incident: IncidentInput
    estimated_amount_eur: Money | None = None
    attachments: list[Text | AttachmentInput] = Field(default_factory=list)


class PolicyInput(BaseModel):
    policy_id: Text
    effective_from: IsoDate
    effective_to: IsoDate
    deductible_eur: Money
    coverage: Text | Annotated[list[Text], Field(min_length=1)]

    @model_validator(mode="after")
    def check_period(self):
        if self.effective_from > self.effective_to:
            raise ValueError("Invalid policy period")
        return self


SourceType = Literal["form", "image", "pdf", "audio", "contract", "audit"]
ConsistencyStatus = Literal["consistent", "ambiguous", "inconsistent"]
DecisionType = Literal["covered", "not_covered", "undetermined"]
RouteType = Literal["automatic", "human_review", "fraud_review"]
FraudRiskLevel = Literal["low", "medium", "high", "unknown"]
ErrorState = Literal[
    "invalid_input",
    "low_quality",
    "extraction_failed",
    "citation_invalid",
    "needs_human_review",
]


class StageStatus(str, Enum):
    OK = "OK"
    DEGRADED_LOW_CONFIDENCE = "DEGRADED_LOW_CONFIDENCE"
    MISSING_DOCUMENT = "MISSING_DOCUMENT"
    EXTRACTION_FAILED = "EXTRACTION_FAILED"
    CONFLICT_DETECTED = "CONFLICT_DETECTED"
    OUT_OF_DOMAIN = "OUT_OF_DOMAIN"


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ReviewItem(Record):
    status: StageStatus
    action: Text
    evidence_ids: list[str] = Field(default_factory=list)


class TraceEvent(Record):
    step: Text
    status: StageStatus
    elapsed_ms: float = Field(ge=0)
    event: str | None = None
    attempt: int | None = None


class ClauseHit(Record):
    clause_id: str
    kind: Literal["COVERAGE", "EXCLUSION", "ENDORSEMENT", "PROCEDURE"]
    score: float
    method: str


class ScoreItem(Record):
    evidence_id: str
    points: int = Field(ge=0, le=100)
    sources: list[str] = Field(min_length=1)
    reason: Text


class GroundedReason(Record):
    statement: Text
    evidence_ids: list[str] = Field(min_length=1)


class EvidenceAttributes(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    incident_date: IsoDate | None = None
    incident_type: Text | None = None
    description: Text | None = None
    declared_amount_eur: Money | None = None
    amount_eur: Money | None = None
    estimate_date: IsoDate | None = None
    zone: str | None = None
    severity: Literal["none", "minor", "moderate", "severe", "unknown"] | None = None
    raw_labels: str | None = None
    needs_vision_api: bool | None = None
    policy_id: Text | None = None
    coverages: list[Text] | None = None
    has_collision_coverage: bool | None = None
    deductible_eur: Money | None = None
    effective_from: IsoDate | None = None
    effective_to: IsoDate | None = None
    within_effective_dates: bool | None = None
    clause_id: str | None = Field(default=None, pattern=r"^C-\d+$")
    title: str | None = None
    kind: Literal["COVERAGE", "EXCLUSION", "ENDORSEMENT", "PROCEDURE"] | None = None
    effect: Literal["allow", "deny"] | None = None
    points: int | None = Field(default=None, ge=0, le=100)
    sources: list[str] | None = None
    transcript: str | None = None
    duration_sec: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    reported_zone: str | None = None
    reported_incident_type: Text | None = None
    transcription_method: Literal["whisper", "gemini", "transcript_file", "unavailable"] | None = None

    def get(self, key, default=None):
        value = getattr(self, key, None)
        return default if value is None else value

    def __getitem__(self, key):
        value = getattr(self, key, None)
        if value is None:
            raise KeyError(key)
        return value

    @model_serializer(mode="wrap")
    def serialize_present(self, handler):
        return {key: value for key, value in handler(self).items() if value is not None}


class EvidenceItem(Record):
    evidence_id: str = Field(..., pattern=r"^ev-[a-z0-9-]+$")
    source_type: SourceType
    source_ref: str = ""
    claim: str
    confidence: float = Field(..., ge=0.0, le=1.0)
    attributes: EvidenceAttributes = Field(default_factory=EvidenceAttributes)

    @model_validator(mode="after")
    def specialist_fields(self):
        allowed = {
            "form": {"incident_date", "incident_type", "description", "declared_amount_eur"},
            "image": {"zone", "severity", "raw_labels", "needs_vision_api"},
            "pdf": {"zone", "amount_eur", "estimate_date"},
            "contract": {"policy_id", "coverages", "has_collision_coverage", "deductible_eur",
                         "effective_from", "effective_to", "within_effective_dates", "clause_id",
                         "title", "kind", "effect"},
            "audit": {"points", "sources"},
            "audio": {"transcript", "duration_sec", "reported_zone", "reported_incident_type", "transcription_method"},
        }
        if self.attributes.model_fields_set - allowed[self.source_type]:
            raise ValueError("Fields do not belong to the source specialist")
        return self


class FraudAssessment(Record):
    base_points: int = Field(default=0, ge=0, le=100)
    scorecard: list[ScoreItem] = Field(default_factory=list)
    total_points: int = Field(default=0, ge=0, le=100)
    score: float = Field(..., ge=0.0, le=1.0)
    signals: list[str] = Field(default_factory=list)
    risk_level: FraudRiskLevel = "low"


class ConsistencyReport(BaseModel):
    status: ConsistencyStatus = "consistent"
    issues: list[str] = Field(default_factory=list)


class ClaimClassification(Record):
    domain: Literal['auto', 'out_of_domain'] = 'auto'
    label: Text
    method: Literal["zero_shot", "declared", "unavailable"]
    score: float | None = Field(default=None, ge=0, le=1)


class EvidenceStore(Record):
    retrieval: list[ClauseHit] = Field(default_factory=list)
    checklist: list[ReviewItem] = Field(default_factory=list)
    claim_id: str
    domain: Literal["auto", "out_of_domain"] = "auto"
    classification: ClaimClassification | None = None
    evidences: list[EvidenceItem] = Field(default_factory=list)
    fraud: FraudAssessment = Field(default_factory=lambda: FraudAssessment(score=0.0, signals=[]))
    consistency: ConsistencyReport = Field(default_factory=ConsistencyReport)

    def valid_citation_ids(self) -> set[str]:
        """All valid citation IDs: every evidence_id + any referenced contract clause_id."""
        ids = {ev.evidence_id for ev in self.evidences}
        for ev in self.evidences:
            clause_id = ev.attributes.get("clause_id")
            if isinstance(clause_id, str) and clause_id:
                ids.add(clause_id)
        return ids

    def to_contract_dict(self) -> dict[str, Any]:
        """Serialize strictly matching contracts/evidence-store.schema.json."""
        return self.model_dump(mode="json")

    @model_validator(mode="after")
    def verify_references(self):
        ids = {e.evidence_id for e in self.evidences}
        if len(ids) != len(self.evidences):
            raise ValueError("Duplicate evidence IDs")
        for item in self.evidences:
            refs = item.attributes.get("sources", [])
            if set(refs) - ids or item.evidence_id in refs:
                raise ValueError("Unresolved or self-referencing evidence")
        for item in self.fraud.scorecard:
            if item.evidence_id not in ids or not set(item.sources) <= ids:
                raise ValueError("Unresolved fraud evidence")
        if any(set(item.evidence_ids) - ids for item in self.checklist):
            raise ValueError("Unresolved checklist evidence")
        return self


class ArbiterDecision(BaseModel):
    """Structured output returned by the Blind Arbiter (Gemini or deterministic fallback)."""

    decision: DecisionType
    route: RouteType
    eligible_amount_eur: float | None = None
    citations: list[str] = Field(default_factory=list)
    confidence: float = Field(..., ge=0.0, le=1.0)
    needs_human_review: bool
    explanation: str
    letter_draft: str = ""

    @field_validator("citations")
    @classmethod
    def strip_citations(cls, value: list[str]) -> list[str]:
        return [c.strip() for c in value if c and c.strip()]


class DecisionOutput(BaseModel):
    """Final observable output for a claim (RESULTS_EXPECTATIONS.md)."""

    claim_id: str
    decision: DecisionType
    route: RouteType
    fraud_score: float = Field(..., ge=0.0, le=1.0)
    fraud_risk: FraudRiskLevel
    fraud_signals: list[str] = Field(default_factory=list)
    eligible_amount_eur: float | None = None
    citations: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    confidence: float = Field(..., ge=0.0, le=1.0)
    needs_human_review: bool
    explanation: str
    letter_draft: str = ""
    status: StageStatus = StageStatus.OK
    checklist: list[ReviewItem] = Field(default_factory=list)
    trace: list[TraceEvent] = Field(default_factory=list)
    reasoning: list[GroundedReason] = Field(default_factory=list)
    error_state: ErrorState | None = None
    latency_ms: float = 0.0
    mode: Literal["gemini", "fallback_deterministic"] = "fallback_deterministic"
