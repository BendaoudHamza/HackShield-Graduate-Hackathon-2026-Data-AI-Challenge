"""Regles metier DETERMINISTES (CODE). Lisent UNIQUEMENT l'EvidenceStore, jamais les pieces brutes.

Ce module calcule des faits (police active, exclusion, pieces manquantes, montant eligible).
La DECISION (couvert / revue humaine / revue fraude) n'est pas prise ici : elle viendra du
garde-fou, qui combine ces faits avec la fraude et la coherence.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Optional

from .schemas import EvidenceStore, RuleResult

# Type de sinistre declare -> garantie necessaire dans la police
COVERAGE_BY_INCIDENT = {
    "collision": "collision_damage",
    "theft": "theft",
    "glass_breakage": "glass",
}
# Type de sinistre exclu d'office -> clause du contrat qui l'exclut (C-02 : panne mecanique)
EXCLUDED_INCIDENT_TYPES = {"mechanical_failure": "C-02"}


def _attr(store: EvidenceStore, evidence_id: str, key: str) -> Optional[Any]:
    ev = store.get(evidence_id)
    return None if ev is None else ev.attributes.get(key)


def apply_rules(store: EvidenceStore) -> RuleResult:
    notes: list[str] = []

    # -- police active a la date du sinistre ---------------------------------
    raw_date = _attr(store, "ev-form-incident-date", "incident_date")
    raw_from = _attr(store, "ev-policy-period", "effective_from")
    raw_to = _attr(store, "ev-policy-period", "effective_to")
    policy_active = False
    if raw_date and raw_from and raw_to:
        d, start, end = (date.fromisoformat(x) for x in (raw_date, raw_from, raw_to))
        policy_active = start <= d <= end
        if not policy_active:
            notes.append(f"sinistre du {d} hors periode de validite de la police ({start} -> {end})")
    else:
        notes.append("date du sinistre ou periode de la police absente de l'EvidenceStore")

    # -- exclusion et garantie ------------------------------------------------
    incident_type = _attr(store, "ev-form-incident-type", "incident_type")
    exclusion_clause = EXCLUDED_INCIDENT_TYPES.get(incident_type)
    if exclusion_clause:
        notes.append(f"type de sinistre exclu ({incident_type}) -> clause {exclusion_clause}")
    coverage_list = _attr(store, "ev-policy-coverage", "coverage") or []
    needed = COVERAGE_BY_INCIDENT.get(incident_type)
    coverage_applies = exclusion_clause is None and needed is not None and needed in coverage_list
    if exclusion_clause is None and not coverage_applies:
        notes.append(f"garantie requise {needed!r} absente de la police ou type de sinistre inconnu")

    # -- pieces manquantes ----------------------------------------------------
    missing: list[str] = []
    estimate = _attr(store, "ev-pdf-estimate-amount", "amount_eur")
    if estimate is None:
        missing.append("repair_estimate")
    if not store.by_source("image"):
        missing.append("damage_photo")

    # -- franchise et montant eligible (clause C-05) ---------------------------
    # On cherche la preuve de la police qui contient la franchise 
    # (Contourne le bug de store.get() qui renvoie None)
    deductible = 0.0
    for ev in store.evidences:
        if ev.evidence_id == "ev-policy-deductible" and "deductible_eur" in ev.attributes:
            deductible = float(ev.attributes["deductible_eur"])
            break
            
    eligible: Optional[float] = None
    if policy_active and coverage_applies and estimate is not None:
        eligible = round(max(float(estimate) - deductible, 0.0), 2)

    return RuleResult(
        policy_active=policy_active,
        coverage_applies=coverage_applies,
        exclusion_clause=exclusion_clause, 
        missing_evidence=missing,          
        eligible_amount_eur=eligible,      
        deductible_eur=deductible,         # <-- AJOUT CRUCIAL ICI
        notes=notes
    )