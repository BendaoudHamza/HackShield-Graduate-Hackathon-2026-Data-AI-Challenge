"""EvidenceStore — implémentation Pydantic du contrat officiel.

Miroir exact de `contracts/evidence-store.schema.json` :
  - evidences[] : evidence_id (^ev-[a-z0-9-]+$), source_type, source_ref,
    claim, confidence ∈ [0,1], attributes ;
  - fraud : score ∈ [0,1] + signals[] ;
  - consistency : status ∈ {consistent, ambiguous, inconsistent} + issues[].

Le validateur de citations est la garantie anti-hallucination : toute
référence à une preuve inexistante lève `CitationInvalidError` et reste
observable dans l'audit (état `citation_invalid`).
"""
from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

EVIDENCE_ID_PATTERN = re.compile(r"^ev-[a-z0-9-]+$")
SOURCE_TYPES = ("form", "image", "pdf", "audio", "contract")
CONSISTENCY_STATUSES = ("consistent", "ambiguous", "inconsistent")


class EvidenceItem(BaseModel):
    """Une conclusion structure écrite par un agent spécialisé."""

    model_config = ConfigDict(extra="forbid")

    evidence_id: str
    source_type: Literal["form", "image", "pdf", "audio", "contract"]
    source_ref: str = ""
    claim: str
    confidence: float = Field(ge=0.0, le=1.0)
    attributes: dict[str, Any] = Field(default_factory=dict)

    @field_validator("evidence_id")
    @classmethod
    def _validate_evidence_id(cls, value: str) -> str:
        if not EVIDENCE_ID_PATTERN.match(value):
            raise ValueError(
                f"evidence_id invalide : '{value}' (attendu : ^ev-[a-z0-9-]+$)"
            )
        return value


class FraudAssessment(BaseModel):
    """Score de risque de fraude (0-1) et signaux explicatifs."""

    score: float = Field(ge=0.0, le=1.0)
    signals: list[str] = Field(default_factory=list)


class ConsistencyAssessment(BaseModel):
    """Statut de cohérence inter-documents du dossier."""

    status: Literal["consistent", "ambiguous", "inconsistent"]
    issues: list[str] = Field(default_factory=list)


class EvidenceStore(BaseModel):
    """Espace structuré commun — SEULE source autorisée pour l'arbitre."""

    model_config = ConfigDict(extra="forbid")

    claim_id: str
    domain: Literal["auto"]
    evidences: list[EvidenceItem]
    fraud: FraudAssessment
    consistency: ConsistencyAssessment

    # ------------------------------------------------------------------ API
    def evidence_ids(self) -> set[str]:
        return {e.evidence_id for e in self.evidences}

    def get(self, evidence_id: str) -> EvidenceItem | None:
        return next((e for e in self.evidences if e.evidence_id == evidence_id), None)

    def by_source_type(self, source_type: str) -> list[EvidenceItem]:
        return [e for e in self.evidences if e.source_type == source_type]

    def add_evidence(self, item: EvidenceItem) -> None:
        """Ajoute une preuve ; refuse les doublons d'identifiant."""
        if item.evidence_id in self.evidence_ids():
            raise ValueError(f"evidence_id dupliqué : {item.evidence_id}")
        self.evidences.append(item)

    def validate_citations(self, citations: list[str]) -> list[str]:
        """Vérifie chaque citation ; retourne les identifiants invalides.

        Un identifiant de clause (C-xx) est valide s'il est référencé dans
        les attributs d'une preuve de source `contract` — sinon il est
        signalé comme citation invalide.
        """
        known = self.evidence_ids()
        clause_ids: set[str] = set()
        for e in self.evidences:
            for cid in e.attributes.get("clause_ids", []) or []:
                clause_ids.add(str(cid))
            if e.attributes.get("clause_id"):
                clause_ids.add(str(e.attributes["clause_id"]))
        invalid: list[str] = []
        for c in citations:
            if c in known or c in clause_ids:
                continue
            invalid.append(c)
        return invalid

    def to_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


class CitationInvalidError(ValueError):
    """Une décision cite une preuve absente de l'EvidenceStore."""


def assert_citations_valid(store: EvidenceStore, citations: list[str]) -> None:
    """Garde-fou : lève CitationInvalidError si une citation n'existe pas."""
    invalid = store.validate_citations(citations)
    if invalid:
        raise CitationInvalidError(
            f"citation_invalid : preuves inexistantes dans l'EvidenceStore : {invalid}"
        )
