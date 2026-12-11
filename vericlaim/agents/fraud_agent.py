"""Agregateur de fraude (F5).

Score = combinaison "noisy-OR" de signaux explicables, chacun relie a des preuves :
    score = 1 - prod(1 - poids_i * confiance_i)
Un signal faible ne peut pas, a lui seul, depasser son poids ; plusieurs signaux
independants s'additionnent sans depasser 1. Les poids sont documentes dans checks.py.

Un score n'est jamais une preuve de fraude (clause C-04) : il ne fait que router
vers une revue fraude humaine.

Option : `ml_score` permet d'ajouter la probabilite d'un modele appris
(notebook 01_fraud_eda_model.ipynb, donnees fraud_oracle) comme un signal de plus.
"""
from __future__ import annotations

from dataclasses import dataclass

from vericlaim.agents.checks import Finding, evidence_sufficient, run_checks
from vericlaim.config import FRAUD_REVIEW_THRESHOLD
from vericlaim.schemas import Evidence, Fraud

MEDIUM_THRESHOLD = 0.2
ML_WEIGHT = 0.3


@dataclass
class FraudAssessment:
    fraud: Fraud
    signals: list[Finding]
    sufficient: bool
    risk: str


def risk_level(score: float, sufficient: bool) -> str:
    """Des signaux forts suffisent a classer "high" meme si une piece manque (l'absence d'une piece ne
    peut pas faire baisser le risque). Sous le seuil, sans preuves suffisantes : "unknown"."""
    if score >= FRAUD_REVIEW_THRESHOLD:
        return "high"
    if not sufficient:
        return "unknown"
    return "medium" if score >= MEDIUM_THRESHOLD else "low"


def score_fraud(evidences: list[Evidence], ml_score: float | None = None) -> FraudAssessment:
    signals = [f for f in run_checks(evidences) if f.fraud_weight > 0]
    if ml_score is not None:
        signals.append(Finding("ml_model", f"probabilite du modele appris = {ml_score:.2f}", [],
                               "ambiguity", ML_WEIGHT, ml_score))
    keep = 1.0
    for s in signals:
        keep *= 1 - s.fraud_weight * s.confidence
    score = round(1 - keep, 3)
    sufficient = evidence_sufficient(evidences)
    return FraudAssessment(Fraud(score=score, signals=[s.as_text() for s in signals]),
                           signals, sufficient, risk_level(score, sufficient))
