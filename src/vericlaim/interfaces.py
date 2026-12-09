"""Signatures communes : ce que chaque personne doit fournir a l'autre.

PERSONNE A (pipeline et decision)         PERSONNE B (extraction, fraude, evaluation)
-----------------------------------       -----------------------------------------
validate_claim(ctx)  -> ValidationResult  form_agent(ctx)      -> list[Evidence]
policy_agent(ctx)    -> list[Evidence]    document_agent(ctx)  -> list[Evidence]
apply_rules(store)   -> RuleResult        image_agent(ctx)     -> list[Evidence]
expected_decision()  -> Decision (garde)  compute_fraud(store) -> FraudResult
arbiter(...)         -> Decision          check_consistency(store) -> ConsistencyResult
run_claim(claim_id)  -> Decision          retrieve_clauses(store)  -> list[Clause]

Un agent d'extraction recoit un `ClaimContext` et renvoie des `Evidence` deja valides.
Il ne touche jamais au fichier EvidenceStore : c'est l'orchestrateur (code) qui ajoute
les preuves au store.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Optional

from .loader import AttachmentRef
from .schemas import (
    Claim,
    Clause,
    ConsistencyResult,
    Decision,
    ErrorState,
    Evidence,
    EvidenceStore,
    FraudResult,
    Policy,
    RuleResult,
)


@dataclass
class ClaimContext:
    """Tout ce qu'un agent d'extraction a le droit de lire (pieces brutes comprises)."""

    claim: Claim
    policy: Optional[Policy]
    attachments: list[AttachmentRef] = field(default_factory=list)


@dataclass
class ValidationResult:
    ok: bool
    error_state: Optional[ErrorState] = None
    reasons: list[str] = field(default_factory=list)


class ExtractionError(Exception):
    """Un agent n'a pas pu extraire une information utilisable (etat: extraction_failed / low_quality)."""

    def __init__(self, message: str, state: ErrorState = "extraction_failed"):
        super().__init__(message)
        self.state = state


# --- alias de types : les fonctions a ecrire doivent respecter ces signatures ---
ExtractionAgent = Callable[[ClaimContext], list[Evidence]]
Validator = Callable[[ClaimContext], ValidationResult]
RuleEngine = Callable[[EvidenceStore], RuleResult]
FraudScorer = Callable[[EvidenceStore], FraudResult]
ConsistencyChecker = Callable[[EvidenceStore], ConsistencyResult]
ClauseRetriever = Callable[[EvidenceStore], list[Clause]]
# L'arbitre lit UNIQUEMENT l'EvidenceStore, les clauses et le resultat des regles (jamais les pieces brutes).
Arbiter = Callable[[EvidenceStore, list[Clause], RuleResult], Decision]
