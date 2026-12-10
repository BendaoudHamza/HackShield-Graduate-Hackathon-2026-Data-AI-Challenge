"""Step 5 - explainable fraud-risk score (deterministic).

score = 1 - prod(1 - w_i) over contradiction signals (noisy-OR). Each signal keeps the
evidence ids behind it. A high score is a reason for HUMAN fraud review, never proof of
fraud (clause C-04). A learned second opinion (TabPFN, fraud_ml.py) can add ONE extra signal,
citing the same evidence, when its probability is >= 0.5. Missing evidence and image quality are deliberately NOT fraud
signals (clause C-03).
"""
from __future__ import annotations

from typing import Any

from .config import FRAUD_REVIEW_THRESHOLD

# Weight = "how likely is this contradiction on its own to come from fraud". We set them by
# hand from the claim-handling logic, not by training, so a jury can read and argue each one:
#  - 0.45: facts that are very hard to explain honestly (quote dated BEFORE the accident, quote
#    amount far above the claimed amount, the same photo already used in another case);
#  - 0.40: the vehicle in the documents is not the insured vehicle;
#  - 0.15-0.20: one source disagrees with another on zone/severity/date - often a typo or a
#    clumsy declaration, so one of them alone never crosses the 0.5 review threshold;
#  - 0.05: weak cues (late quote, suspicious words in the narrative) that only count in a pile.
# Two medium contradictions give 1-(0.8*0.8)=0.36 (still "medium"); a high one plus a medium
# one gives 0.56 and sends the case to fraud review.
WEIGHTS = {
    ("amount_mismatch", "high"): 0.45, ("amount_mismatch", "medium"): 0.20,
    ("estimate_before_incident", "high"): 0.45, ("estimate_late", "low"): 0.05,
    ("severity_mismatch", "medium"): 0.20, ("narrative_cue", "low"): 0.05,
    ("declared_damage_not_visible", "medium"): 0.20, ("zone_mismatch_declaration", "medium"): 0.20,
    ("zone_mismatch_estimate", "medium"): 0.20, ("zone_mismatch_human_entry", "medium"): 0.15,
    ("vehicle_mismatch", "high"): 0.40, ("document_rejected", "high"): 0.15,
    ("photo_reused", "high"): 0.45,
    ("audio_date_mismatch", "medium"): 0.20, ("audio_zone_mismatch", "medium"): 0.20,
}


# The learned model is capped on purpose: on its own it can never push a clean case over the
# review threshold (0.30 < 0.5), it can only reinforce contradictions the rules already found.
ML_MIN_PROBABILITY = 0.5   # TabPFN only adds a signal above this
ML_MAX_WEIGHT = 0.30       # and never weighs more than one medium contradiction + a bit


def score(findings: list[dict[str, Any]], use_ml: bool = True) -> dict[str, Any]:
    # noisy-OR: `keep` is the probability that NONE of the signals is due to fraud; each
    # independent signal multiplies it by (1 - w). The score is 1 - keep, always in [0, 1),
    # and adding a signal can only raise it (monotone, easy to explain to a claim handler).
    signals, keep = [], 1.0
    for f in findings:
        w = WEIGHTS.get((f["code"], f["severity"]))
        if w is None and f["code"].startswith("verif_") and f["kind"] == "contradiction":
            w = 0.35 if f["severity"] == "high" else 0.15  # cross-document contradiction signals
        if w is None:
            continue  # missing pieces / blurry photos are not fraud (clause C-03): no weight on purpose
        keep *= 1 - w
        signals.append({"code": f["code"], "weight": w, "message": f["message"], "evidence_ids": f["evidence_ids"]})
    ml = None
    if use_ml:
        try:
            from .fraud_ml import get_model
            ml = get_model().predict(findings)
        except Exception as exc:  # noqa: BLE001 - the learned model is a second opinion, never a blocker
            ml = {"error": f"{type(exc).__name__}: {exc}"}
    # `and signals`: with zero rule contradiction there is nothing to cite, so the model's
    # opinion is shown in the UI but does not change the score (every point of score must
    # point to evidence the handler can open).
    if ml and ml.get("probability", 0) >= ML_MIN_PROBABILITY and signals:
        w = round(ML_MAX_WEIGHT * ml["probability"], 4)
        keep *= 1 - w
        # The model has no evidence of its own: it cites the evidence of the rule signals it combined.
        ids = sorted({i for sg in signals for i in sg["evidence_ids"]})[:6]
        signals.append({"code": "ml_fraud_probability", "weight": w,
                        "message": f"{ml['model']} : probabilite de fraude {ml['probability']:.2f} "
                                   f"(combinaison de : {', '.join(ml['active_features']) or '-'})",
                        "evidence_ids": ids})
    s = round(1 - keep, 4)
    level = "low" if s < 0.25 else ("medium" if s < FRAUD_REVIEW_THRESHOLD else "high")
    return {"score": s, "level": level, "threshold": FRAUD_REVIEW_THRESHOLD, "signals": signals, "ml": ml}
