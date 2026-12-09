"""Agregateur de risque de fraude : score explicable a partir de signaux ponderes.

score = 1 - (1 - base) * prod(1 - poids_i)  (combinaison "noisy-OR", bornee dans [0, 1])

Un score eleve declenche une REVUE, jamais une accusation (clause C-04 :
"A fraud signal is not, by itself, proof of fraud").
"""

from __future__ import annotations

from .consistency import Finding
from .models import Evidence, FraudAssessment, FraudSignal

BASE_RATE = 0.05
REVIEW_THRESHOLD = 0.5      # >= : revue fraude
LOW_THRESHOLD = 0.3         # < : risque faible
HIGH_THRESHOLD = 0.6        # >= : risque eleve
NEW_POLICY_DAYS = 30
HIGH_AMOUNT_EUR = 8000

# poids par type de constat de coherence
WEIGHTS = {
    "estimate_before_incident": 0.45,
    "declared_before_incident": 0.45,
    "amount_mismatch": 0.40,
    "zone_mismatch_image_estimate": 0.35,
    "zone_mismatch_description_image": 0.30,
    "severity_mismatch": 0.20,
    "no_damage_visible": 0.20,
    "amount_gap": 0.10,
    "late_declaration": 0.10,
}


def _risk(score: float) -> str:
    if score >= HIGH_THRESHOLD:
        return "high"
    if score >= LOW_THRESHOLD:
        return "medium"
    return "low"


def assess(evidences: list[Evidence], findings: list[Finding], evidence_complete: bool) -> FraudAssessment:
    signals: list[FraudSignal] = []
    for fd in findings:
        if fd.code in WEIGHTS:
            signals.append(FraudSignal(code=fd.code, description=fd.message,
                                       weight=WEIGHTS[fd.code], evidence_ids=fd.evidence_ids))

    # signaux contextuels (faibles, documentes comme sources de faux positifs)
    period = next((e for e in evidences if e.attributes.get("kind") == "policy_period"), None)
    if period and period.attributes.get("days_since_start") is not None:
        days = period.attributes["days_since_start"]
        if 0 <= days < NEW_POLICY_DAYS:
            signals.append(FraudSignal(code="new_policy", weight=0.15, evidence_ids=[period.evidence_id],
                                       description=f"Sinistre {days} jours apres la prise d'effet de la police."))
    amount = next((e for e in evidences if e.attributes.get("kind") == "declared_amount"), None)
    if amount and amount.attributes["amount_eur"] >= HIGH_AMOUNT_EUR:
        signals.append(FraudSignal(code="high_amount", weight=0.10, evidence_ids=[amount.evidence_id],
                                   description=f"Montant declare eleve ({amount.attributes['amount_eur']:g} EUR)."))

    keep = 1 - BASE_RATE
    for s in signals:
        keep *= 1 - s.weight
    score = round(1 - keep, 3)

    risk = _risk(score)
    assessable = evidence_complete
    # pieces manquantes : on n'invente pas un risque "faible" (C-03)
    if not evidence_complete and score < REVIEW_THRESHOLD:
        risk = "unknown"

    texts = [f"[{s.code}] {s.description} (poids {s.weight}, preuves: {', '.join(s.evidence_ids)})" for s in signals]
    if not texts:
        texts = ["Aucun signal de fraude detecte dans les preuves disponibles."]
    return FraudAssessment(score=score, signals=texts, detailed_signals=signals,
                           risk_level=risk, assessable=assessable)
