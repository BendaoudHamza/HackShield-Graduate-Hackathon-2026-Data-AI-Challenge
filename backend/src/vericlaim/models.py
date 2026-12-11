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


# --------------------------------------------------------------------------- policy RAG (spec 005)

Aspect = Literal["dates", "cover_exclusion", "evidence", "contradictions", "amount"]


class Clause(BaseModel):
    """One clause of the general conditions, with what its text says it is about. `guarantees` are the guarantees it
    names (none: a general clause); `excludes` the incident types an exclusion clause names besides its guarantee.
    """

    clause_id: str
    title: str
    text: str
    kind: Literal["coverage", "exclusion", "general"]
    guarantees: tuple[str, ...] = ()
    excludes: tuple[str, ...] = ()


class PolicyQuery(BaseModel):
    """One question about the claim, written by code from verified records (`filled_from`), never from free text."""

    aspect: Aspect
    text: str
    filled_from: list[str]
    semantic: str = ""  # the same question without the claim's numbers and dates: what the neural readers read


Reader = Literal["keywords", "dense", "rerank"]


class ClauseHit(BaseModel):
    """A clause found for one question. `reader` is the reader that found it (`rerank` first, then `keywords`, then
    `dense`), or `rule` for an exclusion always kept; `score` is that reader's score. `scores` holds every reader's
    score, `found_by` every reader whose threshold the clause reached.
    """

    clause_id: str
    aspect: Aspect
    score: float = Field(ge=0, le=1)
    rank: int = Field(ge=1)
    reader: Literal["keywords", "dense", "rerank", "rule"]
    in_policy: bool  # the clause is general, or its guarantee is one the policy bought
    scores: dict[Reader, float] = Field(default_factory=dict)
    found_by: list[Reader] = Field(default_factory=list)


class ConditionCheck(BaseModel):
    """One condition of a clause, answered from the claim's records. A missing fact is `unknown`, never `false`."""

    clause_id: str
    condition: str
    value: Literal["true", "false", "unknown"]
    evidence_ids: list[str] = Field(default_factory=list)
