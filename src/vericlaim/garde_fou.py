"""Garde-fou (CODE) : la decision et le routage sont fixes ici, jamais par le LLM."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from .fraud import HIGH_RISK, MEDIUM_RISK
from .schemas import ErrorState, EvidenceStore, RuleResult

KNOWN_TYPES = {"collision", "theft", "glass_breakage", "mechanical_failure"}


@dataclass
class Verdict:
    decision: str
    route: str
    reason: str
    citations: list[str] = field(default_factory=list)
    eligible_amount_eur: Optional[float] = None
    error_state: Optional[ErrorState] = None


def _cite(store: EvidenceStore, *ids: str) -> list[str]:
    """Ne garde que les preuves presentes ; les clauses C-xx passent telles quelles."""
    return [i for i in ids if i.startswith("C-") or i in store.ids()]


def expected_decision(
    store: EvidenceStore, rules: RuleResult, error_state: Optional[ErrorState] = None
) -> Verdict:
    images = [e.evidence_id for e in store.by_source("image")]
    incident = store.get("ev-form-incident-type")
    kind = incident.attributes.get("incident_type") if incident else None

    def review(reason, *cites, state: ErrorState = "needs_human_review", route="human_review"):
        return Verdict("undetermined", route, reason, _cite(store, *cites), None, state)

    # 1. dossier invalide ou agent en echec : on ne conclut rien sur des donnees partielles
    if error_state:
        return review("Dossier invalide ou extraction incomplete.", state=error_state)
    needed = {"ev-form-incident-date", "ev-form-incident-type", "ev-policy-period", "ev-policy-coverage",
              "ev-policy-deductible"}
    if not needed <= store.ids():
        return review("Informations de base absentes du dossier.", state="extraction_failed")
    # 2. contradictions fortes
    if store.fraud.score >= HIGH_RISK:
        return review(
            "Contradictions importantes a verifier avant toute decision.",
            "ev-form-amount-declared", "ev-form-incident-date", "ev-pdf-estimate-amount",
            "ev-pdf-estimate-date", "C-01", "C-04", route="fraud_review",
        )
    # 3. exclusions et validite, AVANT les pieces manquantes
    if rules.exclusion_clause:
        return Verdict("not_covered", "automatic", "Type de sinistre exclu par le contrat.",
                       _cite(store, "ev-form-incident-type", "ev-policy-coverage", rules.exclusion_clause))
    if not rules.policy_active:
        return Verdict("not_covered", "automatic", "Sinistre hors de la periode de validite de la police.",
                       _cite(store, "ev-form-incident-date", "ev-policy-period", "C-01"))
    if kind not in KNOWN_TYPES:
        return review("Type de sinistre non reconnu.", "ev-form-incident-type")
    if kind != "collision":  # le contrat fourni n'a de clause de garantie que pour la collision
        return review("Aucune clause du contrat ne permet de conclure automatiquement.",
                      "ev-form-incident-type", "ev-policy-coverage")
    if not rules.coverage_applies:
        return review("La police ne mentionne pas la garantie collision.", "ev-policy-coverage", "C-01")
    # 4. pieces manquantes
    if rules.missing_evidence:
        return review("Piece manquante : " + ", ".join(rules.missing_evidence) + ".",
                      "ev-form-incident-description", *images, "C-03")
    # 5. doute
    if store.consistency.status != "consistent" or store.fraud.score >= MEDIUM_RISK:
        return review("Incoherences a verifier.", "ev-form-incident-date", "ev-pdf-estimate-amount",
                      *images, "C-04")
    return Verdict(
        "covered", "automatic", "Collision couverte.",
        _cite(store, "ev-form-incident-date", "ev-policy-period", "ev-pdf-estimate-amount",
              "ev-policy-deductible", *images, "C-01", "C-05"),
        rules.eligible_amount_eur,
    )
