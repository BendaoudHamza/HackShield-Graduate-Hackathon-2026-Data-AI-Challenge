"""The two contracts of the decision (plan section 3): the EvidenceStore the arbiter reads, and the DecisionRecord it
writes (results/<claim_id>.json). Both follow contracts/evidence-store.schema.json and RESULTS_EXPECTATIONS.md.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from vericlaim.evidence import Evidence

ErrorState = Literal["invalid_input", "low_quality", "extraction_failed", "citation_invalid", "needs_human_review"]
REVIEW_THRESHOLD = 0.5  # fraud score from which a claim goes to fraud review (plan section 5)


class Fraud(BaseModel):
    """What the fraud aggregator found. Each signal is one sentence that ends with its evidence ids."""

    score: float = Field(ge=0, le=1)
    signals: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)  # the records behind the signals, for the citations
    not_checked: list[str] = Field(default_factory=list)  # signals of the plan that are not built yet


class Consistency(BaseModel):
    """What the consistency auditor found across the sources. Each issue ends with its evidence ids."""

    status: Literal["consistent", "ambiguous", "inconsistent"]
    issues: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)


class EvidenceStore(BaseModel):
    """Everything the arbiter may read about one claim, and nothing else: no path, no file, no database row."""

    claim_id: str
    domain: Literal["auto"] = "auto"
    evidences: list[Evidence]
    fraud: Fraud
    consistency: Consistency


class DecisionRecord(BaseModel):
    """One decision (plan section 3.2), plus the routing rule that made it and the general conditions version it
    cites.
    """

    claim_id: str
    decision: Literal["covered", "not_covered", "undetermined"]
    route: Literal["automatic", "human_review", "fraud_review"]
    fraud_score: float = Field(ge=0, le=1)
    fraud_risk: Literal["low", "medium", "high", "unknown"]
    fraud_signals: list[str]
    eligible_amount_eur: float | None
    citations: list[str] = Field(min_length=1)  # clause ids (C-xx) and evidence ids (ev-...)
    confidence: float = Field(ge=0, le=1)
    needs_human_review: bool
    explanation: str = Field(min_length=1)
    error_state: ErrorState | None = None
    review_threshold: float = REVIEW_THRESHOLD
    rule: int = Field(ge=1, le=7)  # the line of the routing table that decided
    contract_version: int | None = None
