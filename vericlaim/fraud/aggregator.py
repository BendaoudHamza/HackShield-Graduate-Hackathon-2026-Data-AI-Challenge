"""Fraud aggregator: explainable weighted signals combined with a noisy-OR.

    score = 1 - prod_i (1 - w_i * s_i)        w_i = signal weight, s_i = strength in [0, 1]

Each signal cites the evidence it is computed from. The score is a review-priority indicator, never proof of
fraud (clause C-04). Weights and thresholds are fixed before the hidden evaluation (rules-freeze tag).
"""

from __future__ import annotations

from datetime import date

from vericlaim.models import EvidenceStore, FraudAssessment, FraudSignal, StageResult
from vericlaim.policy_logic import clause_for, coverage_status, relevant_quotes
from vericlaim.specialists.base import AGENT_VERSION

AGENT = f"fraud_aggregator@{AGENT_VERSION}"

WEIGHTS = {
    "quote_predates_incident": 0.60,
    "quote_long_after_incident": 0.40,
    "amount_inflation": 0.60,
    "quote_photo_zone_mismatch": 0.50,
    "severity_overstatement": 0.20,
    "description_zone_mismatch": 0.20,
    "late_reporting": 0.15,
    "incident_soon_after_policy_start": 0.20,
    "duplicate_document": 0.40,
    "photo_predates_incident": 0.40,
    "photo_reused": 0.50,
}
PHASH_MAX_DISTANCE = 8  # bits out of 64: near-identical photo (recompressed, resized, lightly edited)
THRESHOLDS = {"medium": 0.25, "high": 0.50}
TEMPORAL_SIGNALS = {  # consistency issue code -> signal
    "quote-before-incident": "quote_predates_incident",
    "quote-long-after-incident": "quote_long_after_incident",
    "late-reporting": "late_reporting",
    "photo-before-incident": "photo_predates_incident",
}
AMOUNT_RATIO_START, AMOUNT_RATIO_FULL = 1.10, 2.00
EARLY_POLICY_DAYS = 30


def _clip(x: float) -> float:
    return max(0.0, min(1.0, x))


def risk_level(score: float) -> str:
    return "high" if score >= THRESHOLDS["high"] else "medium" if score >= THRESHOLDS["medium"] else "low"


def _hamming(a: str, b: str) -> int:
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def run_fraud(store: EvidenceStore, history_hashes: dict[str, str] | None = None,
              photo_history: list[dict] | None = None) -> tuple[FraudAssessment, StageResult]:
    """``history_hashes`` maps sha256 -> claim_id of previously processed claims (duplicate-document signal);
    ``photo_history`` lists {phash, sha256, claim_id, ref} of their photos (photo-reuse signal, D-20).
    None disables a signal (kit default, docs/DECISIONS.md D-08)."""
    fraud_clause = clause_for(store, "fraud")
    clause_ids = [fraud_clause.attributes["clause_id"]] if fraud_clause else []
    signals: list[FraudSignal] = []

    def add(sid: str, strength: float, description: str, ids: list[str]):
        strength = _clip(strength)
        ids = [i for i in ids if store.get(i)]
        if strength > 0 and ids:
            w = WEIGHTS[sid]
            signals.append(FraudSignal(signal_id=sid, description=description, weight=w, strength=round(strength, 3),
                                       contribution=round(w * strength, 4), evidence_ids=ids, clause_ids=clause_ids))

    for iss in store.consistency.issue_details:
        code = iss.issue_id.split("-", 2)[-1]  # iss-NN-<code>, see audit/consistency.py
        if code in TEMPORAL_SIGNALS:
            add(TEMPORAL_SIGNALS[code], 1.0, iss.description, iss.evidence_ids)
        elif iss.kind == "zone" and iss.materiality == "material":
            add("quote_photo_zone_mismatch", 1.0, iss.description, iss.evidence_ids)
        elif iss.kind == "zone":
            add("description_zone_mismatch", 1.0, iss.description, iss.evidence_ids)
        elif iss.kind == "severity":
            add("severity_overstatement", 1.0, iss.description, iss.evidence_ids)

    # Amount inflation uses the ratio itself (graded), on relevant quotes only.
    est = store.get("ev-form-estimated-amount")
    for p in relevant_quotes(store):
        qa = store.get(f"{p}-amount")
        if est and qa and qa.attributes.get("amount_eur"):
            ratio = float(est.attributes["amount_eur"]) / float(qa.attributes["amount_eur"])
            add("amount_inflation", (ratio - AMOUNT_RATIO_START) / (AMOUNT_RATIO_FULL - AMOUNT_RATIO_START),
                f"Claimed amount is {ratio:.2f}x the repair quote.", [est.evidence_id, qa.evidence_id])

    inc, period = store.get("ev-form-incident-date"), store.get("ev-policy-period")
    if inc and period:
        days = (date.fromisoformat(inc.attributes["incident_date"])
                - date.fromisoformat(period.attributes["effective_from"])).days
        if 0 <= days < EARLY_POLICY_DAYS:
            add("incident_soon_after_policy_start", 1.0, f"The incident occurred {days} day(s) after the policy "
                "started.", [inc.evidence_id, period.evidence_id])

    if history_hashes is not None and (atts := store.get("ev-form-attachments")):
        for a in atts.attributes.get("attachments", []):
            if a.get("sha256") in history_hashes:
                add("duplicate_document", 1.0, f"Attachment {a['path']} is identical to a file in claim "
                    f"{history_hashes[a['sha256']]}.", [atts.evidence_id])

    if photo_history:
        atts = store.get("ev-form-attachments")
        sha_of = {a.get("attachment_id"): a.get("sha256") for a in (atts.attributes.get("attachments", [])
                                                                    if atts else [])}
        for img in store.by_source("image"):
            ph, sha = img.attributes.get("phash"), sha_of.get(img.attributes.get("attachment_id"))
            if not ph:
                continue
            for h in photo_history:  # byte-identical files are already the duplicate_document signal
                if h["claim_id"] != store.claim_id and h["sha256"] != sha and \
                        (dist := _hamming(ph, h["phash"])) <= PHASH_MAX_DISTANCE:
                    add("photo_reused", 1.0, f"{img.source_ref.split('#')[0]} is visually near-identical to "
                        f"{h['ref']} in claim {h['claim_id']} (perceptual hash distance {dist}/64).",
                        [img.evidence_id])
                    break

    prod = 1.0
    for s in signals:
        prod *= 1 - s.contribution
    score = round(1 - prod, 4)

    cov = coverage_status(store)
    # The core fraud checks (quote date, amount) need a related repair document. Without one, fraud cannot be
    # assessed on an in-scope claim (C-03: missing evidence is not fraud) -> risk 'unknown' (DECISIONS.md D-11).
    # For a claim outside cover there is no payable amount; risk is assessed on the file as filed.
    assessable = bool(relevant_quotes(store)) or cov.status in ("excluded", "not_in_coverage", "outside_period")
    level = risk_level(score) if assessable else "unknown"
    fa = FraudAssessment(score=score, signals=[f"{s.signal_id}: {s.description}" for s in signals], risk_level=level,
                         assessable=assessable, signal_details=signals, thresholds=dict(THRESHOLDS))
    stage = StageResult(stage="fraud_aggregator", status="ok",
                        message=f"score {score:.2f} ({level}), {len(signals)} signal(s)")
    return fa, stage
