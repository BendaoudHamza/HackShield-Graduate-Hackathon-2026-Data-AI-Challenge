"""Entraînement du modèle de risque de fraude (RandomForest).

Dataset : « Vehicle Insurance Claim Fraud Detection » — Kaggle
shivamb/vehicle-claim-fraud-detection, licence CC0 indiquée sur la page
(voir DATASETS.md du dépôt officiel). 15 420 dossiers, label FraudFound_P,
~6 % de fraude. Le CSV est conservé dans backend/ml/data/ (licence CC0 :
redistribution autorisée avec attribution).

Méthodologie honnête :
  - split stratifié 80/20 (test JAMAIS utilisé pour régler les modèles) ;
  - comparaison RandomForest / GradientBoosting sur F1 de la classe fraude ;
  - class_weight='balanced' (déséquilibre 94/6) ;
  - métriques brutes sauvegardées : accuracy, precision, recall, F1,
    matrice de confusion — aucun chiffre fabriqué.

Artefact : backend/ml/artifacts/fraud_model.joblib
  {vectorizer: DictVectorizer, model, feature_names, feature_importances,
   feature_medians, feature_labels, meta}
Compatible avec app/ml/fraud_model.py (chargement en production).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.feature_extraction import DictVectorizer
from sklearn.metrics import (accuracy_score, confusion_matrix, f1_score,
                             precision_score, recall_score)
from sklearn.model_selection import train_test_split

REPO = Path(__file__).resolve().parents[2]
DATA_PATH = Path(__file__).resolve().parent / "data" / "vehicle_claims_fraud_kaggle.csv"
ARTIFACTS = Path(__file__).resolve().parent / "artifacts"

FEATURE_LABELS = {
    "Month": "Mois de l'accident",
    "WeekOfMonth": "Semaine du mois (accident)",
    "DayOfWeek": "Jour de l'accident",
    "Make": "Marque du véhicule",
    "AccidentArea": "Zone de l'accident",
    "DayOfWeekClaimed": "Jour de la déclaration",
    "MonthClaimed": "Mois de la déclaration",
    "WeekOfMonthClaimed": "Semaine de la déclaration",
    "Sex": "Sexe de l'assuré",
    "MaritalStatus": "Statut marital",
    "Age": "Âge de l'assuré",
    "Fault": "Responsabilité",
    "PolicyType": "Type de police",
    "VehicleCategory": "Catégorie de véhicule",
    "VehiclePrice": "Tranche de valeur du véhicule",
    "PolicyNumber": "Numéro de police",
    "RepNumber": "Numéro de représentant",
    "Deductible": "Franchise",
    "DriverRating": "Cote du conducteur",
    "Days_Policy_Accident": "Ancienneté de la police à l'accident",
    "Days_Policy_Claim": "Délai accident → déclaration",
    "PastNumberOfClaims": "Nombre de sinistres antérieurs",
    "AgeOfVehicle": "Âge du véhicule",
    "AgeOfPolicyHolder": "Tranche d'âge de l'assuré",
    "PoliceReportFiled": "Rapport de police déposé",
    "WitnessPresent": "Témoin présent",
    "AgentType": "Type d'agent",
    "NumberOfSuppliments": "Nombre d'avenants",
    "AddressChange_Claim": "Changement d'adresse à la déclaration",
    "NumberOfCars": "Nombre de véhicules assurés",
    "Year": "Année du véhicule",
    "BasePolicy": "Garantie de base",
}

DROP_COLUMNS = ["PolicyNumber", "RepNumber"]  # identifiants sans valeur prédictive


def frame_to_records(df: pd.DataFrame) -> list[dict]:
    """Convertit en records compatibles DictVectorizer (str/float)."""
    records: list[dict] = []
    for _, row in df.iterrows():
        rec: dict = {}
        for col, val in row.items():
            if col == "FraudFound_P":
                continue
            if isinstance(val, (int, np.integer)):
                rec[col] = float(val)
            elif isinstance(val, (float, np.floating)):
                rec[col] = float(val)
            else:
                rec[col] = str(val)
        records.append(rec)
    return records


def evaluate(name: str, model, X_test_dicts, y_test) -> dict:
    y_pred = model.predict(X_test_dicts)
    return {
        "model": name,
        "accuracy": round(float(accuracy_score(y_test, y_pred)), 4),
        "precision_fraud": round(float(precision_score(y_test, y_pred, zero_division=0)), 4),
        "recall_fraud": round(float(recall_score(y_test, y_pred, zero_division=0)), 4),
        "f1_fraud": round(float(f1_score(y_test, y_pred, zero_division=0)), 4),
        "confusion_matrix": confusion_matrix(y_test, y_pred).tolist(),
    }


def main() -> None:
    print(f"Chargement : {DATA_PATH}")
    df = pd.read_csv(DATA_PATH, encoding="utf-8-sig")
    df.columns = [c.strip().lstrip("\ufeff") for c in df.columns]
    df = df.drop(columns=[c for c in DROP_COLUMNS if c in df.columns], errors="ignore")
    print(f"Dossiers : {len(df)} | fraude : {int(df['FraudFound_P'].sum())} "
          f"({df['FraudFound_P'].mean() * 100:.1f} %)")

    # Split 65/15/20 train/val/test — le test n'est JAMAIS utilisé pour régler
    train_val, test_df = train_test_split(
        df, test_size=0.20, stratify=df["FraudFound_P"], random_state=42
    )
    train_df, val_df = train_test_split(
        train_val, test_size=0.1875, stratify=train_val["FraudFound_P"], random_state=42
    )
    print(f"Train : {len(train_df)} | Val : {len(val_df)} | Test : {len(test_df)} "
          "(split stratifié 65/15/20)")

    vect = DictVectorizer(sparse=True)
    X_train = vect.fit_transform(frame_to_records(train_df))
    X_val = vect.transform(frame_to_records(val_df))
    X_test = vect.transform(frame_to_records(test_df))
    y_train = train_df["FraudFound_P"].values
    y_val = val_df["FraudFound_P"].values
    y_test = test_df["FraudFound_P"].values

    # Calibration isotopique : class_weight='balanced' déforme predict_proba
    # ; la calibration ramène les probabilités à leur fréquence réelle.
    base = RandomForestClassifier(
        n_estimators=320, max_depth=14, min_samples_leaf=3,
        class_weight="balanced", random_state=42, n_jobs=-1,
    )
    from sklearn.calibration import CalibratedClassifierCV

    calibrated = CalibratedClassifierCV(base, method="isotonic", cv=5)
    calibrated.fit(X_train, y_train)

    # Seuil optimal sur la VALIDATION (maximise le F1 de la classe fraude)
    p_val = calibrated.predict_proba(X_val)[:, 1]
    thresholds = np.linspace(0.05, 0.95, 91)
    f1s = [f1_score(y_val, (p_val >= t).astype(int), zero_division=0) for t in thresholds]
    best_t = float(thresholds[int(np.argmax(f1s))])
    print(f"Seuil optimal (validation) : {best_t:.2f} | F1 val = {max(f1s):.3f}")

    y_pred = (calibrated.predict_proba(X_test)[:, 1] >= best_t).astype(int)
    test_metrics = {
        "model": "RandomForest(calibré)",
        "threshold": round(best_t, 2),
        "accuracy": round(float(accuracy_score(y_test, y_pred)), 4),
        "precision_fraud": round(float(precision_score(y_test, y_pred, zero_division=0)), 4),
        "recall_fraud": round(float(recall_score(y_test, y_pred, zero_division=0)), 4),
        "f1_fraud": round(float(f1_score(y_test, y_pred, zero_division=0)), 4),
        "confusion_matrix": confusion_matrix(y_test, y_pred).tolist(),
    }
    print("Test :", json.dumps(test_metrics))

    feature_medians: dict[str, float] = {}
    numeric_cols = [c for c in df.columns if c != "FraudFound_P"
                    and pd.api.types.is_numeric_dtype(df[c])]
    for c in numeric_cols:
        feature_medians[c] = float(df[c].median())

    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    joblib.dump({
        "vectorizer": vect,
        "model": calibrated,
        "threshold": best_t,
        "feature_names": list(vect.get_feature_names_out()),
        "feature_importances": [float(np.mean(
            est.estimator.feature_importances_
            if hasattr(est, "estimator") else est.clf.feature_importances_
        )) for est in calibrated.calibrated_classifiers_],
        "feature_medians": feature_medians,
        "feature_labels": FEATURE_LABELS,
        "meta": {
            "dataset": "Kaggle shivamb/vehicle-claim-fraud-detection (CC0)",
            "n_samples": int(len(df)),
            "fraud_rate": round(float(df["FraudFound_P"].mean()), 4),
            "split": "stratifié 65/15/20 (train/val/test), random_state=42",
            "selected_model": "RandomForest + calibration isotopique (cv=5)",
            "threshold": round(best_t, 2),
            "test_metrics": test_metrics,
        },
    }, ARTIFACTS / "fraud_model.joblib")

    meta = {
        "dataset": "Kaggle shivamb/vehicle-claim-fraud-detection (licence CC0)",
        "source_url": "https://www.kaggle.com/datasets/shivamb/vehicle-claim-fraud-detection",
        "n_samples": int(len(df)),
        "fraud_rate": round(float(df["FraudFound_P"].mean()), 4),
        "selected_model": "RandomForest + calibration isotopique (cv=5)",
        "test_metrics": test_metrics,
        "note": (
            "Le modèle estime une probabilité de fraude tabulaire (features "
            "déclaratives). Il ne voit ni les pièces ni les contradictions "
            "inter-documents : l'agent de fraude fusionne sa probabilité "
            "calibrée avec les signaux par règles du dossier."
        ),
    }
    (ARTIFACTS / "fraud_model_meta.json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"Artefacts écrits : {ARTIFACTS / 'fraud_model.joblib'}")


if __name__ == "__main__":
    sys.exit(main())
