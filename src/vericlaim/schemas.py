"""Typed contracts of the pipeline (owner: AI). Matches contracts/evidence-store.schema.json.

Everything downstream of the extractors talks through these models only.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

EVIDENCE_ID_RE = re.compile(r"^ev-[a-z0-9-]+$")

Status = Literal[
    "ok",
    "invalid_input",
    "low_quality",
    "extraction_failed",
    "citation_invalid",
    "needs_human_review",
]
Route = Literal["automatic", "human_review", "fraud_review"]
CoverageDecision = Literal["covered", "not_covered", "undetermined"]
FraudLevel = Literal["low", "medium", "high", "unknown"]


# ----------------------------------------------------------------- inputs
class Incident(BaseModel):
    date: date
    type: str
    description: str = ""


class ClaimInput(BaseModel):
    claim_id: str = Field(min_length=1)
    policy_id: str = Field(min_length=1)
    incident: Incident
    estimated_amount_eur: float = Field(gt=0)
    attachments: list[str] = Field(default_factory=list)
    reported_by: str = "policyholder"


class Policy(BaseModel):
    policy_id: str
    product: str
    effective_from: date
    effective_to: date
    coverage: list[str]
    deductible_eur: float = Field(ge=0)


# --------------------------------------------------------- evidence store
class Evidence(BaseModel):
    evidence_id: str
    source_type: Literal["form", "image", "pdf", "audio", "contract"]
    source_ref: str = ""
    claim: str
    confidence: float = Field(ge=0, le=1)
    attributes: dict[str, Any] = Field(default_factory=dict)

    @field_validator("evidence_id")
    @classmethod
    def _check_id(cls, v: str) -> str:
        if not EVIDENCE_ID_RE.match(v):
            raise ValueError(f"evidence_id must match {EVIDENCE_ID_RE.pattern}: {v!r}")
        return v


class Issue(BaseModel):
    code: str
    message: str
    evidence_ids: list[str] = Field(default_factory=list)


class Consistency(BaseModel):
    status: Literal["consistent", "ambiguous", "inconsistent"] = "consistent"
    issues: list[str] = Field(default_factory=list)  # human readable
    details: list[Issue] = Field(default_factory=list)  # machine readable


class FraudResult(BaseModel):
    score: float = Field(default=0.0, ge=0, le=1)
    level: FraudLevel = "unknown"
    signals: list[str] = Field(default_factory=list)
    signal_codes: list[str] = Field(default_factory=list)


class ClauseHit(BaseModel):
    """A contract clause retrieved for this claim (the only clauses the arbiter may cite)."""
    clause_id: str
    title: str
    score: float
    matched_terms: list[str] = Field(default_factory=list)


class MatrixCell(BaseModel):
    """One cross-modal check: pair of sources x field -> OK / CONFLICT / UNKNOWN / EXCLUDED."""
    pair: str
    check: str
    status: Literal["OK", "CONFLICT", "UNKNOWN", "EXCLUDED"]
    detail: str
    evidence_ids: list[str] = Field(default_factory=list)


class EvidenceStore(BaseModel):
    claim_id: str
    domain: Literal["auto"] = "auto"
    evidences: list[Evidence] = Field(default_factory=list)
    fraud: FraudResult = Field(default_factory=FraudResult)
    consistency: Consistency = Field(default_factory=Consistency)
    clauses: list[ClauseHit] = Field(default_factory=list)
    matrix: list[MatrixCell] = Field(default_factory=list)

    def add(self, ev: Evidence) -> None:
        if ev.evidence_id in self.ids():
            raise ValueError(f"duplicate evidence_id: {ev.evidence_id}")
        self.evidences.append(ev)

    def extend(self, evs: list[Evidence]) -> None:
        for e in evs:
            self.add(e)

    def ids(self) -> set[str]:
        return {e.evidence_id for e in self.evidences}

    def clause_ids(self) -> set[str]:
        return {h.clause_id for h in self.clauses}

    def get(self, evidence_id: str) -> Evidence | None:
        for e in self.evidences:
            if e.evidence_id == evidence_id:
                return e
        return None

    def attr(self, evidence_id: str, key: str, default: Any = None) -> Any:
        ev = self.get(evidence_id)
        return ev.attributes.get(key, default) if ev else default


# --------------------------------------------------------------- decision
class Decision(BaseModel):
    claim_id: str
    status: Status = "ok"
    decision: CoverageDecision = "undetermined"
    route: Route = "human_review"
    fraud_score: float = 0.0
    fraud_level: FraudLevel = "unknown"
    fraud_signals: list[str] = Field(default_factory=list)
    eligible_amount_eur: float | None = None
    citations: list[str] = Field(default_factory=list)
    confidence: float = Field(default=0.0, ge=0, le=1)
    needs_human_review: bool = True
    explanation: str = ""
    what_would_change: list[str] = Field(default_factory=list)  # counterfactuals
    errors: list[str] = Field(default_factory=list)
    latency_ms: float | None = None
