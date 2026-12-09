"""Modeles de donnees partages par tous les agents.

L'EvidenceStore reprend exactement le contrat `contracts/evidence-store.schema.json`
(il est en plus valide contre ce schema JSON dans `validator.py`).
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


# --------------------------------------------------------------------------- erreurs

class ErrorState(str, Enum):
    """Etats d'erreur minimaux demandes par ARCHITECTURE.md."""

    INVALID_INPUT = "invalid_input"
    LOW_QUALITY = "low_quality"
    EXTRACTION_FAILED = "extraction_failed"
    CITATION_INVALID = "citation_invalid"
    NEEDS_HUMAN_REVIEW = "needs_human_review"


class PipelineIssue(BaseModel):
    state: ErrorState
    step: str
    message: str
    source_ref: str | None = None


# --------------------------------------------------------------------------- entree

class Attachment(BaseModel):
    kind: Literal["image", "pdf", "text", "unknown"]
    path: str  # chemin absolu resolu
    declared_type: str | None = None
    exists: bool = True
    view: str | None = None  # vue de la photo declaree par l'assure (prise de vue guidee), ex. "front_left"


class Policy(BaseModel):
    policy_id: str
    product: str | None = None
    effective_from: str | None = None
    effective_to: str | None = None
    coverage: list[str] = Field(default_factory=list)
    deductible_eur: float = 0.0


class Claim(BaseModel):
    """Dossier normalise (les deux formats du depot sont acceptes)."""

    claim_id: str
    domain: str = "auto"
    declared_at: str | None = None
    incident_date: str | None = None
    incident_type: str | None = None
    incident_type_inferred: bool = False
    description: str = ""
    location: str | None = None
    estimated_amount_eur: float | None = None
    policy_id: str | None = None
    policy: Policy | None = None
    attachments: list[Attachment] = Field(default_factory=list)
    source_path: str  # chemin du fichier de dossier, pour les source_ref


# --------------------------------------------------------------------------- EvidenceStore

SourceType = Literal["form", "image", "pdf", "audio", "contract"]


class Evidence(BaseModel):
    evidence_id: str = Field(pattern=r"^ev-[a-z0-9-]+$")
    source_type: SourceType
    source_ref: str
    claim: str
    confidence: float = Field(ge=0, le=1)
    attributes: dict[str, Any] = Field(default_factory=dict)


class FraudSignal(BaseModel):
    code: str
    description: str
    weight: float = Field(ge=0, le=1)
    evidence_ids: list[str] = Field(default_factory=list)


class FraudAssessment(BaseModel):
    score: float = Field(ge=0, le=1)
    signals: list[str]  # format du schema officiel (texte lisible)
    # champs additionnels (autorises par le schema) pour l'explicabilite
    detailed_signals: list[FraudSignal] = Field(default_factory=list)
    risk_level: Literal["low", "medium", "high", "unknown"] = "low"
    assessable: bool = True


CheckStatus = Literal["passed", "failed", "not_executed", "not_applicable"]


class Consistency(BaseModel):
    status: Literal["consistent", "ambiguous", "inconsistent"]
    issues: list[str]
    # etat de chaque controle croise : un controle "not_executed" (donnee manquante)
    # est une incertitude, jamais un succes implicite.
    checks: dict[str, CheckStatus] = Field(default_factory=dict)


class EvidenceStore(BaseModel):
    claim_id: str
    domain: Literal["auto"] = "auto"
    evidences: list[Evidence]
    fraud: FraudAssessment
    consistency: Consistency

    def ids(self) -> set[str]:
        return {e.evidence_id for e in self.evidences}

    def get(self, evidence_id: str) -> Evidence | None:
        return next((e for e in self.evidences if e.evidence_id == evidence_id), None)

    def by_source(self, source_type: str) -> list[Evidence]:
        return [e for e in self.evidences if e.source_type == source_type]

    def find(self, kind: str) -> list[Evidence]:
        """Preuves dont attributes['kind'] == kind."""
        return [e for e in self.evidences if e.attributes.get("kind") == kind]


# --------------------------------------------------------------------------- contrat

class Clause(BaseModel):
    clause_id: str  # ex: C-01
    title: str
    text: str


class RetrievedClause(BaseModel):
    clause_id: str
    title: str
    text: str
    score: float
    query: str


# --------------------------------------------------------------------------- decision

class Reason(BaseModel):
    """Une affirmation de la decision et les preuves qui la soutiennent."""

    text: str
    citations: list[str]


class Decision(BaseModel):
    claim_id: str
    decision: Literal["covered", "not_covered", "undetermined"]
    route: Literal["automatic", "human_review", "fraud_review"]
    fraud_score: float
    fraud_risk: Literal["low", "medium", "high", "unknown"]
    fraud_signals: list[str]
    eligible_amount_eur: float | None
    citations: list[str]
    confidence: float = Field(ge=0, le=1)
    needs_human_review: bool
    explanation: str
    reasons: list[Reason] = Field(default_factory=list)
    status: Literal["ok", "invalid_input", "citation_invalid", "degraded"] = "ok"
    errors: list[PipelineIssue] = Field(default_factory=list)
    letter: str | None = None


class StepTrace(BaseModel):
    step: str
    status: Literal["ok", "failed", "skipped", "retried"]
    duration_ms: float
    detail: str = ""


class ClaimResult(BaseModel):
    decision: Decision
    evidence_store: EvidenceStore | None
    retrieved_clauses: list[RetrievedClause] = Field(default_factory=list)
    trace: list[StepTrace] = Field(default_factory=list)
    total_ms: float = 0.0
