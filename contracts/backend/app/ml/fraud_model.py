"""Chargeur du modèle de fraude (RandomForest entraîné sur Kaggle CC0).

Dataset d'entraînement : « Vehicle Insurance Claim Fraud Detection »
(Kaggle : shivamb/vehicle-claim-fraud-detection, licence CC0 indiquée sur
la page ; 15 420 dossiers, label FraudFound_P, ~6 % de fraude).

L'artefact embarque : pipeline sklearn (préprocesseur + classifieur),
buckets de discrétisation, listes de valeurs catégorielles, métriques de
test et importances de variables. Les champs absents d'une déclaration
sont imputés par la médiane/mode du dataset — chaque imputation est
journalisée dans `used_defaults` pour une explicabilité honnête.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import joblib

from app.config import settings

_FRAUD_ARTIFACT = Path(settings.ml_artifacts_dir) / "fraud_model.joblib"
_bundle: dict[str, Any] | None = None


def load_fraud_model() -> dict[str, Any] | None:
    """Charge (une fois) l'artefact ; None si absent (fallback règles)."""
    global _bundle
    if _bundle is not None:
        return _bundle
    if not _FRAUD_ARTIFACT.exists():
        return None
    payload = joblib.load(_FRAUD_ARTIFACT)
    meta_path = _FRAUD_ARTIFACT.parent / "fraud_model_meta.json"
    if meta_path.exists():
        try:
            payload["meta"] = {**payload.get("meta", {}),
                               **json.loads(meta_path.read_text(encoding="utf-8"))}
        except json.JSONDecodeError:  # pragma: no cover
            pass
    _bundle = payload
    return _bundle


def fraud_model_info() -> dict[str, Any]:
    """Métadonnées du modèle (exposées dans l'UI et le rapport)."""
    bundle = load_fraud_model()
    if bundle is None:
        return {
            "loaded": False,
            "reason": "artefact fraud_model.joblib absent — exécuter backend/ml/train_fraud_model.py",
        }
    meta = dict(bundle.get("meta", {}))
    meta["loaded"] = True
    meta["n_features"] = len(bundle.get("feature_names", []))
    return meta


VEHICLE_PRICE_BUCKETS = [
    (20000, "less than 20000"),
    (29000, "20000 to 29000"),
    (40000, "30000 to 39000"),
    (69000, "40000 to 59000"),
    (float("inf"), "more than 69000"),
]

DAYS_BUCKETS = [
    (5, "none"),
    (15, "1 to 7"),
    (30, "8 to 15"),
    (float("inf"), "more than 30"),
]

PAST_CLAIMS_BUCKETS = [
    (0, "none"),
    (2, "1 to 2"),
    (4, "3 to 5"),
    (float("inf"), "more than 4"),
]

COVERAGE_TO_BASE_POLICY = {
    "collision_damage": "Collision",
    "theft": "All Perils",
    "glass": "All Perils",
    "third_party_liability": "Liability",
}


def bucket(value: float, buckets: list[tuple[float, str]]) -> str:
    for threshold, label in buckets:
        if value <= threshold:
            return label
    return buckets[-1][1]


def claim_feature_vector(
    ctx: Any,
) -> tuple[dict[str, str | float], list[str]]:
    """Construit le vecteur de features du modèle depuis le dossier.

    Retourne (features, used_defaults) : chaque champ imputé est listé
    explicitement (explicabilité honnête des entrées du modèle).
    """
    form = ctx.form or {}
    incident = form.get("incident") or {}
    claimant = form.get("claimant") or {}
    vehicle = form.get("vehicle") or {}
    history = form.get("claim_history") or {}
    policy = ctx.policy

    defaults: list[str] = []
    out: dict[str, str | float] = {}

    # --- champs réellement dérivés du dossier --------------------------
    incident_date = incident.get("date")
    declared_at = str(form.get("declared_at", ""))[:10]
    if incident_date and declared_at:
        try:
            from datetime import date

            gap = (date.fromisoformat(declared_at) - date.fromisoformat(str(incident_date))).days
            out["Days_Policy_Claim"] = bucket(max(gap, 0), DAYS_BUCKETS)
        except ValueError:
            out["Days_Policy_Claim"] = "more than 30"
            defaults.append("Days_Policy_Claim")
    else:
        out["Days_Policy_Claim"] = "more than 30"
        defaults.append("Days_Policy_Claim")

    if policy.effective_from and incident_date:
        try:
            from datetime import date

            days_active = (date.fromisoformat(str(incident_date))
                           - date.fromisoformat(policy.effective_from)).days
            out["Days_Policy_Accident"] = bucket(max(days_active, 0), DAYS_BUCKETS)
        except ValueError:
            out["Days_Policy_Accident"] = "more than 30"
            defaults.append("Days_Policy_Accident")
    else:
        out["Days_Policy_Accident"] = "more than 30"
        defaults.append("Days_Policy_Accident")

    if policy.deductible_eur:
        out["Deductible"] = float(policy.deductible_eur)
    else:
        out["Deductible"] = 400.0
        defaults.append("Deductible")

    coverage = (policy.coverage or ["collision_damage"])[0]
    out["BasePolicy"] = COVERAGE_TO_BASE_POLICY.get(str(coverage), "All Perils")
    out["PolicyType"] = f"{vehicle.get('category', 'Sport')} - {out['BasePolicy']}"

    if isinstance(vehicle.get("value_eur"), (int, float)):
        out["VehiclePrice"] = bucket(float(vehicle["value_eur"]), VEHICLE_PRICE_BUCKETS)
    else:
        out["VehiclePrice"] = "20000 to 29000"
        defaults.append("VehiclePrice")

    if claimant.get("age"):
        out["Age"] = float(claimant["age"])
    else:
        out["Age"] = 36.0
        defaults.append("Age")

    if claimant.get("sex") in ("M", "Male", "male"):
        out["Sex"] = "Male"
    elif claimant.get("sex") in ("F", "Female", "female"):
        out["Sex"] = "Female"
    else:
        out["Sex"] = "Male"
        defaults.append("Sex")

    past = history.get("past_claims_count")
    if isinstance(past, (int, float)):
        out["PastNumberOfClaims"] = bucket(float(past), PAST_CLAIMS_BUCKETS)
    else:
        out["PastNumberOfClaims"] = "none"
        defaults.append("PastNumberOfClaims")

    if isinstance(form.get("police_report_filed"), bool):
        out["PoliceReportFiled"] = "Yes" if form["police_report_filed"] else "No"
    else:
        out["PoliceReportFiled"] = "No"
        defaults.append("PoliceReportFiled")

    if isinstance(form.get("witness_present"), bool):
        out["WitnessPresent"] = "Yes" if form["witness_present"] else "No"
    else:
        out["WitnessPresent"] = "No"
        defaults.append("WitnessPresent")

    # --- champs non collectés par le formulaire : mode du dataset ------
    for key, value in {
        "Make": "Pontiac",
        "AccidentArea": "Urban",
        "DayOfWeekClaimed": "Monday",
        "MonthClaimed": "Jan",
        "WeekOfMonthClaimed": 1,
        "DayOfWeek": "Monday",
        "Month": "Jan",
        "WeekOfMonth": 1,
        "MaritalStatus": "Single",
        "Fault": "Policy Holder",
        "VehicleCategory": vehicle.get("category", "Sport"),
        "RepNumber": 8,
        "DriverRating": 2,
        "AgeOfVehicle": "6 years",
        "AgeOfPolicyHolder": "31 to 35",
        "AgentType": "External",
        "NumberOfSuppliments": "none",
        "AddressChange_Claim": "no change",
        "NumberOfCars": "1 vehicle",
        "Year": 1995,
    }.items():
        if key not in out:
            out[key] = value
            defaults.append(key)

    return out, defaults
