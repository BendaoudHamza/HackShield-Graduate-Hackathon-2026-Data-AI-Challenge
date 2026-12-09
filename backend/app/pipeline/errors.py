"""États d'erreur du pipeline (conformes à ARCHITECTURE.md).

Cinq états minimaux exigés par l'architecture de référence :
  - invalid_input      : dossier incomplet ou type de fichier non supporté ;
  - low_quality        : image, audio ou document inutilisable ;
  - extraction_failed  : extraction partielle ou en échec ;
  - citation_invalid   : preuve citée absente de l'EvidenceStore ;
  - needs_human_review : ambiguité, risque élevé ou confiance insuffisante.
"""
from __future__ import annotations

from enum import Enum


class ErrorState(str, Enum):
    INVALID_INPUT = "invalid_input"
    LOW_QUALITY = "low_quality"
    EXTRACTION_FAILED = "extraction_failed"
    CITATION_INVALID = "citation_invalid"
    NEEDS_HUMAN_REVIEW = "needs_human_review"

    @property
    def label_fr(self) -> str:
        return {
            "invalid_input": "Entrée invalide (dossier incomplet ou format non supporté)",
            "low_quality": "Qualité insuffisante (pièce inutilisable)",
            "extraction_failed": "Extraction partielle ou en échec",
            "citation_invalid": "Citation d'une preuve inexistante",
            "needs_human_review": "Revue humaine requise",
        }[self.value]


class PipelineError(Exception):
    """Erreur de pipeline avec état observable et journalisation."""

    def __init__(self, state: ErrorState, message: str, details: dict | None = None):
        self.state = state
        self.message = message
        self.details = details or {}
        super().__init__(f"[{state.value}] {message}")


class AgentFailure(Exception):
    """Panne d'un agent spécialisé, isolée et journalisée sans casser la chaîne."""

    def __init__(self, agent: str, message: str, recoverable: bool = True):
        self.agent = agent
        self.message = message
        self.recoverable = recoverable
        super().__init__(f"[{agent}] {message}")
