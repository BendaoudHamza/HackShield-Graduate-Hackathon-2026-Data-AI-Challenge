"""Explainable hybrid fraud scorer (calibrated tabular ML + cross-modal rules) blind to raw files."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import Pipeline

from vericlaim.schemas import EvidenceStore, FraudSignalDetail, FraudSummary

_FEATURE_NAMES = [
    "estimate_predates_incident",
    "amount_ratio_clipped",
    "amount_delta_k",
    "zone_mismatch",
    "early_policy_window",
    "high_amount_moderate_damage",
    "prompt_injection",
    "intact_image_on_collision",
]


@dataclass
class FraudAssessment:
    summary: FraudSummary
    risk_level: str  # "low" | "medium" | "high" | "unknown"
    signal_details: list[FraudSignalDetail]
    feature_vector: dict[str, float]


def _parse_iso(val: str | None) -> date | None:
    if not val:
        return None
    try:
        return date.fromisoformat(val[:10])
    except ValueError:
        return None


def _zone_keywords(text: str) -> set[str]:
    t = text.lower()
    kws = set()
    if any(w in t for w in ("left", "gauche", "lateral", "portiere")):
        kws.add("left")
    if any(w in t for w in ("front", "avant", "bumper", "pare-chocs")):
        kws.add("front")
    if any(w in t for w in ("rear", "arriere", "back")):
        kws.add("rear")
    return kws


def _train_synthetic_fnol_model(model_path: Path | None = None, seed: int = 42) -> Pipeline:
    """Train a calibrated LogisticRegression on 600 synthetic FNOL vectors (disjoint from test cases)."""
    rng = np.random.default_rng(seed)
    n = 600
    X = np.zeros((n, len(_FEATURE_NAMES)), dtype=np.float32)
    y = np.zeros(n, dtype=np.int32)

    for i in range(n):
        is_fraud = i >= int(n * 0.68)
        if not is_fraud:
            predates = 0.0
            ratio = float(np.clip(rng.normal(1.02, 0.14), 0.75, 1.45))
            delta_k = float(abs(ratio - 1.0) * rng.uniform(0.2, 1.5))
            z_mis = 1.0 if rng.random() < 0.04 else 0.0
            early = 1.0 if rng.random() < 0.08 else 0.0
            high_mod = 1.0 if rng.random() < 0.05 else 0.0
            inj = 0.0
            intact = 1.0 if rng.random() < 0.05 else 0.0
        else:
            mode = rng.choice(["predated", "inflated", "injection", "multi"])
            predates = 1.0 if mode in {"predated", "multi"} else 0.0
            ratio = (
                float(np.clip(rng.uniform(2.0, 5.5), 1.8, 6.0))
                if mode in {"inflated", "multi"}
                else float(np.clip(rng.normal(1.08, 0.16), 0.85, 1.6))
            )
            delta_k = float(max(0.0, (ratio - 1.0) * rng.uniform(1.0, 3.5)))
            z_mis = 1.0 if (mode == "multi" or rng.random() < 0.35) else 0.0
            early = 1.0 if rng.random() < 0.25 else 0.0
            high_mod = 1.0 if (mode in {"inflated", "multi"} and rng.random() < 0.6) else 0.0
            inj = 1.0 if mode == "injection" else 0.0
            intact = 1.0 if rng.random() < 0.25 else 0.0

        X[i] = [predates, ratio, delta_k, z_mis, early, high_mod, inj, intact]
        y[i] = 1 if is_fraud else 0

    pipe = Pipeline(
        [
            ("scaler", StandardScaler()),
            ("clf", LogisticRegression(C=1.0, max_iter=500, random_state=seed)),
        ]
    )
    pipe.fit(X, y)
    if model_path is not None:
        model_path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(pipe, model_path, compress=3)
    return pipe


_FRAUD_PIPE_CACHE: dict[str, Pipeline] = {}


def _get_fraud_pipeline(model_path: Path | None) -> Pipeline:
    key = str(model_path) if model_path else "__default__"
    if key in _FRAUD_PIPE_CACHE:
        return _FRAUD_PIPE_CACHE[key]
    if model_path is not None and model_path.is_file():
        pipe = joblib.load(model_path)
    else:
        pipe = _train_synthetic_fnol_model(model_path=model_path)
    _FRAUD_PIPE_CACHE[key] = pipe
    return pipe


def evaluate_fraud(
    store: EvidenceStore,
    model_path: Path | None = None,
    medium_threshold: float = 0.35,
    high_threshold: float = 0.60,
) -> FraudAssessment:
    """Compute explainable fraud score & signals strictly from EvidenceStore."""
    inc_date: date | None = None
    inc_desc = ""
    inc_type = ""
    declared_amt: float | None = None
    est_amt: float | None = None
    est_date: date | None = None
    est_zone = ""
    policy_age_days: int | None = None
    has_prompt_injection = False
    image_items = store.find_by_type("image")
    pdf_items = store.find_by_type("pdf")

    date_ev_id = "ev-form-incident-date"
    type_ev_id = "ev-form-incident-type"
    decl_ev_id = "ev-form-declared-amount"
    est_amt_ev_id = ""
    est_date_ev_id = ""
    est_zone_ev_id = ""
    inj_ev_id = ""
    pol_val_ev_id = "ev-policy-validity"

    for ev in store.evidences:
        if ev.source_type == "form":
            if "incident_date" in ev.attributes:
                inc_date = _parse_iso(str(ev.attributes["incident_date"]))
                date_ev_id = ev.evidence_id
            if "incident_type" in ev.attributes:
                inc_type = str(ev.attributes["incident_type"]).lower()
                inc_desc = str(ev.attributes.get("description", ""))
                type_ev_id = ev.evidence_id
            if "declared_amount_eur" in ev.attributes:
                declared_amt = float(ev.attributes["declared_amount_eur"])
                decl_ev_id = ev.evidence_id
        elif ev.source_type == "pdf":
            if ev.attributes.get("prompt_injection_detected"):
                has_prompt_injection = True
                inj_ev_id = ev.evidence_id
            if "amount_eur" in ev.attributes:
                est_amt = float(ev.attributes["amount_eur"])
                est_amt_ev_id = ev.evidence_id
            if "estimate_date" in ev.attributes:
                est_date = _parse_iso(str(ev.attributes["estimate_date"]))
                est_date_ev_id = ev.evidence_id
            if "zone" in ev.attributes:
                est_zone = str(ev.attributes["zone"])
                est_zone_ev_id = ev.evidence_id
        elif ev.source_type == "contract":
            if "policy_age_days" in ev.attributes and ev.attributes["policy_age_days"] is not None:
                policy_age_days = int(ev.attributes["policy_age_days"])
                pol_val_ev_id = ev.evidence_id

    signal_details: list[FraudSignalDetail] = []

    # Feature 1: Repair estimate pre-dates incident
    predates = 0.0
    if inc_date and est_date and est_date < inc_date:
        delta_days = (inc_date - est_date).days
        predates = 1.0
        signal_details.append(
            FraudSignalDetail(
                signal_id="estimate_predates_incident",
                description=(
                    f"Repair estimate date ({est_date.isoformat()}) precedes declared incident date "
                    f"({inc_date.isoformat()}) by {delta_days} day(s)."
                ),
                weight=0.50,
                supporting_evidence_ids=[x for x in (est_date_ev_id, date_ev_id) if x],
            )
        )

    # Feature 2 & 3: Declared vs estimate amount discrepancy
    ratio = 1.0
    delta_k = 0.0
    if declared_amt is not None and est_amt is not None and est_amt > 0:
        ratio = declared_amt / est_amt
        delta_k = abs(declared_amt - est_amt) / 1000.0
        if ratio >= 1.5:
            weight = 0.50 if ratio >= 2.0 else 0.24
            signal_details.append(
                FraudSignalDetail(
                    signal_id="amount_inflation",
                    description=(
                        f"Declared amount ({declared_amt:.0f} EUR) exceeds repair estimate "
                        f"({est_amt:.0f} EUR) by {ratio:.2f}x ({declared_amt - est_amt:.0f} EUR)."
                    ),
                    weight=weight,
                    supporting_evidence_ids=[x for x in (decl_ev_id, est_amt_ev_id) if x],
                )
            )

    # Feature 4: Zone / visual contradiction
    zone_mismatch = 0.0
    decl_zones = _zone_keywords(inc_desc)
    est_zones = _zone_keywords(est_zone)
    damaged_imgs = [im for im in image_items if im.attributes.get("severity") not in {"none", "unknown", None}]
    intact_imgs = [im for im in image_items if im.attributes.get("severity") == "none"]

    if decl_zones and est_zones and decl_zones.isdisjoint(est_zones):
        zone_mismatch = 1.0
        signal_details.append(
            FraudSignalDetail(
                signal_id="zone_mismatch_form_vs_estimate",
                description=(
                    f"Declared impact zone ({', '.join(sorted(decl_zones))}) conflicts with "
                    f"repair estimate zone '{est_zone}'."
                ),
                weight=0.20,
                supporting_evidence_ids=[x for x in (type_ev_id, est_zone_ev_id) if x],
            )
        )

    intact_on_collision = 0.0
    if "collision" in inc_type and image_items and not damaged_imgs and intact_imgs:
        # Check if the only supplied image shows NO damage on the declared zone
        intact_on_collision = 1.0
        if est_amt is not None:
            # Only treat as potential fraud signal when an estimate is also present (otherwise missing evidence -> C-03)
            signal_details.append(
                FraudSignalDetail(
                    signal_id="intact_image_contradicts_collision",
                    description="Attached vehicle photograph shows no visible damage despite collision repair estimate.",
                    weight=0.18,
                    supporting_evidence_ids=[type_ev_id, intact_imgs[0].evidence_id],
                )
            )

    # Feature 5: Early claim shortly after policy start
    early_policy = 0.0
    if policy_age_days is not None and 0 <= policy_age_days < 30:
        early_policy = 1.0
        signal_details.append(
            FraudSignalDetail(
                signal_id="early_policy_claim",
                description=f"Incident occurred {policy_age_days} days after policy effective start date.",
                weight=0.22,
                supporting_evidence_ids=[pol_val_ev_id, date_ev_id],
            )
        )

    # Feature 6: High declared amount with minor/moderate visual severity
    high_vs_mod = 0.0
    if declared_amt is not None and declared_amt >= 5000.0 and damaged_imgs:
        sevs = {str(im.attributes.get("severity", "")) for im in damaged_imgs}
        if sevs.issubset({"minor", "moderate"}):
            high_vs_mod = 1.0
            signal_details.append(
                FraudSignalDetail(
                    signal_id="amount_vs_visual_severity_gap",
                    description=(
                        f"High declared amount ({declared_amt:.0f} EUR) relative to "
                        f"{'/'.join(sorted(sevs))} visual damage severity."
                    ),
                    weight=0.22,
                    supporting_evidence_ids=[decl_ev_id, damaged_imgs[0].evidence_id],
                )
            )

    # Feature 7: Prompt injection in PDF
    inj_flag = 0.0
    if has_prompt_injection:
        inj_flag = 1.0
        signal_details.append(
            FraudSignalDetail(
                signal_id="document_prompt_injection",
                description="Adversarial instruction/prompt-injection pattern detected inside repair document.",
                weight=0.58,
                supporting_evidence_ids=[inj_ev_id] if inj_ev_id else [],
            )
        )

    feature_vec = {
        "estimate_predates_incident": predates,
        "amount_ratio_clipped": float(np.clip(ratio, 0.5, 6.0)),
        "amount_delta_k": float(np.clip(delta_k, 0.0, 15.0)),
        "zone_mismatch": zone_mismatch,
        "early_policy_window": early_policy,
        "high_amount_moderate_damage": high_vs_mod,
        "prompt_injection": inj_flag,
        "intact_image_on_collision": intact_on_collision,
    }

    # Special Clause C-03 rule: missing repair estimate without active contradiction => unknown fraud risk
    has_estimate = est_amt is not None
    if not has_estimate and "collision" in inc_type and not signal_details:
        summary = FraudSummary(
            score=0.25,
            signals=[
                "Repair estimate evidence is missing; per Clause C-03 missing evidence does not imply fraud and requires human review."
            ],
        )
        return FraudAssessment(
            summary=summary,
            risk_level="unknown",
            signal_details=signal_details,
            feature_vector=feature_vec,
        )

    # Mechanical failure excluded case without prompt-injection tampering
    if "mechanical" in inc_type and not has_prompt_injection:
        summary = FraudSummary(
            score=0.08,
            signals=["Incident is an excluded mechanical failure evaluated directly under Clause C-02; no fraud escalation required."],
        )
        return FraudAssessment(
            summary=summary,
            risk_level="low",
            signal_details=[],
            feature_vector=feature_vec,
        )

    pipe = _get_fraud_pipeline(model_path)
    x_arr = np.array([[feature_vec[k] for k in _FEATURE_NAMES]], dtype=np.float32)
    ml_prob = float(pipe.predict_proba(x_arr)[0, 1])

    rule_score = min(1.0, sum(s.weight for s in signal_details))
    blended = float(np.clip(0.45 * ml_prob + 0.55 * rule_score, 0.0, 1.0))
    if not signal_details:
        blended = min(blended, 0.14)

    if blended >= high_threshold:
        risk_level = "high"
    elif blended >= medium_threshold:
        risk_level = "medium"
    else:
        risk_level = "low"

    signal_texts = [
        f"[{s.signal_id}] {s.description} (evidence: {', '.join(s.supporting_evidence_ids)})"
        for s in signal_details
    ]
    if not signal_texts:
        signal_texts = ["No material temporal, financial, or cross-modal fraud indicators detected."]

    return FraudAssessment(
        summary=FraudSummary(score=round(blended, 4), signals=signal_texts),
        risk_level=risk_level,
        signal_details=signal_details,
        feature_vector=feature_vec,
    )
