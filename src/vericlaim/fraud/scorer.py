"""Fraud scorer v1 (owner: Data/Bilal improves this file; interface is frozen).

score_fraud(store) -> FraudResult. Reads ONLY the EvidenceStore (consistency issues).
Every point of score is tied to a readable signal. A score is a triage hint, never proof.
"""
from __future__ import annotations

from ..schemas import EvidenceStore, FraudResult

FRAUD_LOW_MAX = 0.30   # < 0.30  -> low
FRAUD_HIGH_MIN = 0.60  # >= 0.60 -> high (fraud review)
BASE = 0.05
WEIGHTS = {"DATE_ORDER": 0.35, "AMOUNT_MISMATCH": 0.40, "IMAGE_NO_DAMAGE": 0.15, "OUT_OF_PERIOD": 0.15,
           "PHOTO_REUSE": 0.50, "AMOUNT_VS_SEVERITY": 0.35, "DATE_YEAR_TYPO": 0.0}


def score_fraud(store: EvidenceStore) -> FraudResult:
    codes, signals, score = [], [], BASE
    for issue in store.consistency.details:
        w = WEIGHTS.get(issue.code)
        if w is not None:
            score += w
            codes.append(issue.code)
            signals.append(f"[{issue.code} +{w:.2f}] {issue.message}")
    incomplete = [i for i in store.consistency.details if i.code in {"MISSING_DOCUMENT", "EXTRACTION_PROBLEM"}]
    for i in incomplete:
        signals.append(f"[INCOMPLETE +0.00] {i.message} (pas une preuve de fraude)")
    score = round(min(1.0, score), 2)
    if score >= FRAUD_HIGH_MIN:
        level = "high"
    elif score >= FRAUD_LOW_MAX:
        level = "medium"
    elif incomplete:
        level = "unknown"
    else:
        level = "low"
    return FraudResult(score=score, level=level, signals=signals, signal_codes=codes)
