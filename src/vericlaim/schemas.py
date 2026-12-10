"""Schemas Pydantic du projet.

REGLE D'EQUIPE : ce fichier est le contrat commun entre les deux personnes.
Une fois pousse, on ne le modifie qu'apres accord de l'autre.

Les modeles EvidenceStore reprennent fidelement `contracts/evidence-store.schema.json`
du starter. Les modeles d'entree (Claim, Policy) reprennent `data/synthetic-dataset/`.
Les modeles de sortie (Decision) suivent `RESULTS_EXPECTATIONS.md` et les valeurs de
`data/synthetic-dataset/expected-results.json`.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

# --------------------------------------------------------------------------
# Constantes
# --------------------------------------------------------------------------
EVIDENCE_ID_PATTERN = re.compile(r"^ev-[a-z0-9-]+$")  # identique au schema JSON du starter
CLAUSE_ID_PATTERN = re.compile(r"^C-\d{2,3}$")  # clauses du contrat : C-01, C-02, ... C-999

SourceType = Literal["form", "image", "pdf", "audio", "contract"]
ConsistencyStatus = Literal["consistent", "ambiguous", "inconsistent"]

CoverageDecision = Literal["covered", "not_covered", "undetermined"]
Route = Literal["automatic", "human_review", "fraud_review"]
FraudRisk = Literal["low", "medium", "high", "unknown"]

# Etats d'erreur minimaux de ARCHITECTURE.md
ErrorState = Literal[
    "invalid_input",  # dossier incomplet ou type de fichier non supporte
    "low_quality",  # image, audio ou document inutilisable
    "extraction_failed",  # extraction partielle ou en echec
    "citation_invalid",  # preuve citee absente de l'EvidenceStore
    "needs_human_review",  # ambiguite, risque eleve ou confiance insuffisante
]


class _Strict(BaseModel):
    """Base : on refuse les champs inconnus pour detecter vite les fautes de frappe."""

    model_config = ConfigDict(extra="forbid")


# --------------------------------------------------------------------------
# Entrees : dossier de sinistre, police, clauses du contrat
# --------------------------------------------------------------------------
class Incident(_Strict):
    date: date
    type: str  # ex. "collision", "mechanical_failure"
    description: str


class Claim(_Strict):
    claim_id: str
    policy_id: str
    incident: Incident
    estimated_amount_eur: float = Field(ge=0)
    attachments: list[str] = Field(default_factory=list)  # chemins relatifs au dossier du dataset
    reported_by: str = "policyholder"


class Policy(_Strict):
    policy_id: str
    product: str
    effective_from: date
    effective_to: date
    coverage: list[str]
    deductible_eur: float = Field(ge=0)


class Clause(_Strict):
    clause_id: str
    title: str
    text: str

    @field_validator("clause_id")
    @classmethod
    def _check_clause_id(cls, v: str) -> str:
        if not CLAUSE_ID_PATTERN.match(v):
            raise ValueError(f"clause_id invalide: {v!r} (attendu: C-01, C-02, ...)")
        return v


class ExpectedResult(_Strict):
    """Une ligne de `expected-results.json` : la CORRECTION, jamais une entree du systeme."""

    claim_id: str
    coverage_decision: CoverageDecision
    route: Route
    fraud_risk: FraudRisk
    required_citations: list[str]


# --------------------------------------------------------------------------
# EvidenceStore (voir contracts/evidence-store.schema.json)
# --------------------------------------------------------------------------
class Evidence(_Strict):
    evidence_id: str
    source_type: SourceType
    source_ref: Optional[str] = None
    claim: str  # une phrase factuelle
    confidence: float = Field(ge=0, le=1)
    attributes: dict[str, Any] = Field(default_factory=dict)

    @field_validator("evidence_id")
    @classmethod
    def _check_evidence_id(cls, v: str) -> str:
        if not EVIDENCE_ID_PATTERN.match(v):
            raise ValueError(f"evidence_id invalide: {v!r} (attendu: ^ev-[a-z0-9-]+$)")
        return v


class FraudResult(_Strict):
    score: float = Field(ge=0, le=1, default=0.0)
    signals: list[str] = Field(default_factory=list)


class ConsistencyResult(_Strict):
    status: ConsistencyStatus = "consistent"
    issues: list[str] = Field(default_factory=list)


class EvidenceStore(_Strict):
    claim_id: str
    domain: Literal["auto"] = "auto"
    evidences: list[Evidence] = Field(default_factory=list)
    fraud: FraudResult = Field(default_factory=FraudResult)
    consistency: ConsistencyResult = Field(default_factory=ConsistencyResult)

    # -- acces ----------------------------------------------------------
    def ids(self) -> set[str]:
        return {e.evidence_id for e in self.evidences}

    def get(self, evidence_id: str) -> Optional[Evidence]:
        for e in self.evidences:
            if e.evidence_id == evidence_id:
                return e
        return None

    def by_source(self, source_type: SourceType) -> list[Evidence]:
        return [e for e in self.evidences if e.source_type == source_type]

    # -- ecriture (toujours via le code, jamais directement par un LLM) ---
    def add(self, evidence: Evidence) -> None:
        """Ajoute une preuve deja validee. Refuse un identifiant deja pris."""
        if evidence.evidence_id in self.ids():
            raise ValueError(f"evidence_id deja present: {evidence.evidence_id}")
        self.evidences.append(evidence)

    def extend(self, evidences: list[Evidence]) -> None:
        for e in evidences:
            self.add(e)


# --------------------------------------------------------------------------
# Sorties : resultat des regles et decision finale
# --------------------------------------------------------------------------
class RuleResult(_Strict):
    """Sortie des regles metier DETERMINISTES (code, jamais le LLM)."""

    policy_active: bool
    coverage_applies: bool
    exclusion_clause: Optional[str] = None  # ex. "C-02" si exclusion declenchee
    missing_evidence: list[str] = Field(default_factory=list)
    deductible_eur: float = 0.0
    eligible_amount_eur: Optional[float] = None  # montant calcule par le code
    notes: list[str] = Field(default_factory=list)


class Decision(_Strict):
    """Contenu de `decision.json` (voir RESULTS_EXPECTATIONS.md)."""

    claim_id: str
    decision: CoverageDecision
    route: Route
    fraud_score: float = Field(ge=0, le=1)
    fraud_signals: list[str] = Field(default_factory=list)
    eligible_amount_eur: Optional[float] = None
    citations: list[str] = Field(default_factory=list)  # ev-... et C-xx
    confidence: float = Field(ge=0, le=1)
    needs_human_review: bool
    explanation: str
    error_state: Optional[ErrorState] = None
