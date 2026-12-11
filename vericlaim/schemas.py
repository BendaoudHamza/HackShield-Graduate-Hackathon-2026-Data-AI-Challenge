"""Schemas Pydantic de VeriClaim.

Ils reprennent exactement le contrat fourni par l'organisateur
(contracts/evidence-store.schema.json) et le format de sortie demande
dans RESULTS_EXPECTATIONS.md. Toute donnee qui ne respecte pas ces schemas
est rejetee (regle N4 du referentiel).
"""
from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


# --- Etats d'erreur minimaux (ARCHITECTURE.md) -----------------------------
class ErrorState(str, Enum):
    INVALID_INPUT = "invalid_input"
    LOW_QUALITY = "low_quality"
    EXTRACTION_FAILED = "extraction_failed"
    CITATION_INVALID = "citation_invalid"
    NEEDS_HUMAN_REVIEW = "needs_human_review"


# --- Dossier entrant (data/synthetic-dataset/claims.json) -------------------
class Incident(BaseModel):
    date: str
    type: str
    description: str
    type_inferred: bool = False      # type deduit de la description (format data/sample-claim)


class Claim(BaseModel):
    claim_id: str
    policy_id: str
    incident: Incident
    estimated_amount_eur: float = Field(ge=0)
    attachments: list[str] = Field(default_factory=list)
    reported_by: str


class Policy(BaseModel):
    policy_id: str
    product: str
    effective_from: str | None = None    # absent dans data/sample-claim : periode non verifiable
    effective_to: str | None = None
    coverage: list[str]
    deductible_eur: float = Field(ge=0)


# --- EvidenceStore (contracts/evidence-store.schema.json) -------------------
SourceType = Literal["form", "image", "pdf", "audio", "contract"]


class Evidence(BaseModel):
    evidence_id: str = Field(pattern=r"^ev-[a-z0-9-]+$")
    source_type: SourceType
    source_ref: str | None = None
    claim: str
    confidence: float = Field(ge=0, le=1)
    attributes: dict[str, Any] = Field(default_factory=dict)


class Fraud(BaseModel):
    score: float = Field(ge=0, le=1)
    signals: list[str]


class Consistency(BaseModel):
    status: Literal["consistent", "ambiguous", "inconsistent"]
    issues: list[str]


class EvidenceStore(BaseModel):
    claim_id: str
    domain: Literal["auto"] = "auto"
    evidences: list[Evidence]
    fraud: Fraud
    consistency: Consistency

    def ids(self) -> set[str]:
        return {e.evidence_id for e in self.evidences}


# --- Decision de sortie (RESULTS_EXPECTATIONS.md) ---------------------------
class Decision(BaseModel):
    claim_id: str
    decision: Literal["covered", "not_covered", "undetermined"]
    route: Literal["automatic", "human_review", "fraud_review"]
    fraud_score: float = Field(ge=0, le=1)
    fraud_risk: Literal["low", "medium", "high", "unknown"]
    fraud_signals: list[str]
    eligible_amount_eur: float | None = None
    citations: list[str]
    confidence: float = Field(ge=0, le=1)
    needs_human_review: bool
    explanation: str
    errors: list[ErrorState] = Field(default_factory=list)
