"""Signaux de fraude et coherence (CODE). Lisent UNIQUEMENT l'EvidenceStore.

Un signal est un point a verifier, jamais une preuve de fraude (clause C-04).
Une contradiction materielle sur la date ou le montant suffit a demander une revue fraude (C-04).
Les poids et seuils sont des choix d'equipe, regles sur des cas synthetiques : ils ne sont pas valides.
"""
from __future__ import annotations

import re

from .loader import load_contract_rules
from .schemas import ConsistencyResult, EvidenceStore, FraudResult

HIGH_RISK = 0.6
MEDIUM_RISK = 0.3
W_AMOUNT, W_DATE, W_ZONE, W_NO_DAMAGE = 0.6, 0.6, 0.3, 0.3
AMOUNT_RATIO, AMOUNT_GAP = 2.0, 1000.0
_ORIENTATIONS = ("avant", "arriere", "gauche", "droite")


def _attr(store, evidence_id, key):
    # CORRECTION : On parcourt la liste directement pour contourner le bug de store.get()
    for ev in store.evidences:
        if ev.evidence_id == evidence_id:
            return ev.attributes.get(key)
    return None


def _orientations(text: str) -> set[str]:
    return {w for w in _ORIENTATIONS if re.search(rf"\b{w}\b", text.lower())}


def _signals(store: EvidenceStore) -> list[tuple[float, str]]:
    out: list[tuple[float, str]] = []
    
    declared = _attr(store, "ev-form-amount-declared", "declared_amount_eur")
    estimate = _attr(store, "ev-pdf-estimate-amount", "amount_eur")
    
    if declared is not None and estimate is not None:
        if declared - estimate > AMOUNT_GAP and declared > AMOUNT_RATIO * estimate:
            out.append((W_AMOUNT, f"Ecart a verifier : {declared:g} EUR declares pour un devis de {estimate:g} EUR."))
            
    incident = _attr(store, "ev-form-incident-date", "incident_date")
    quoted = _attr(store, "ev-pdf-estimate-date", "estimate_date")
    
    # Protection si load_contract_rules() echoue ou ne renvoie pas la cle "exclusions"
    try:
        exclusions = load_contract_rules().get("exclusions", [])
    except Exception:
        exclusions = []
        
    excluded = _attr(store, "ev-form-incident-type", "incident_type") in exclusions
    
    if not excluded and incident and quoted and quoted < incident:  # dates ISO : comparaison directe
        out.append((W_DATE, f"Devis date du {quoted}, avant le sinistre declare le {incident}."))

    images = store.by_source("image")
    damaged = [e for e in images if e.attributes.get("damage_visible")]
    
    if images and not damaged:
        out.append((W_NO_DAMAGE, "Aucune image ne montre de dommage."))
        
    zone = _orientations(_attr(store, "ev-pdf-estimate-zone", "zone") or "")
    seen = set().union(*(_orientations(e.attributes.get("zone", "")) for e in damaged))
    
    for a, b in (("gauche", "droite"), ("avant", "arriere")):
        if (a in zone and b not in zone and b in seen and a not in seen) or (
            b in zone and a not in zone and a in seen and b not in seen
        ):
            out.append((W_ZONE, "La zone du devis ne correspond pas a la zone visible sur les images."))
            break
            
    return out


def compute_fraud(store: EvidenceStore) -> FraudResult:
    found = _signals(store)
    return FraudResult(score=round(min(sum(w for w, _ in found), 1.0), 2), signals=[s for _, s in found])


def risk_level(store: EvidenceStore) -> str:
    """Sans devis, rien a comparer : le risque est `unknown`, pas `low`."""
    if store.get("ev-pdf-estimate-amount") is None:
        return "unknown"
    score = store.fraud.score
    return "high" if score >= HIGH_RISK else "medium" if score >= MEDIUM_RISK else "low"


def check_consistency(store: EvidenceStore) -> ConsistencyResult:
    issues = [s for _, s in _signals(store)]
    if issues:
        return ConsistencyResult(status="inconsistent", issues=issues)
    missing = []
    if store.get("ev-pdf-estimate-amount") is None:
        missing.append("Devis absent.")
    if not store.by_source("image"):
        missing.append("Photo absente.")
    return ConsistencyResult(status="ambiguous" if missing else "consistent", issues=missing)