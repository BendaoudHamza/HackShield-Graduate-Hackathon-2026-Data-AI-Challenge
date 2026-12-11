"""Train and evaluate an offline gradient boosting baseline on the Kaggle split."""

import argparse
import csv
import json
from math import sqrt
from pathlib import Path

import joblib
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.feature_extraction import DictVectorizer
from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    precision_recall_curve,
    precision_recall_fscore_support,
    roc_auc_score,
)
from sklearn.model_selection import StratifiedKFold, cross_validate, train_test_split
from sklearn.pipeline import make_pipeline

_ROOT = Path(__file__).resolve().parents[1]
_SEED = 42
_CV_FOLDS = 3
_TARGET = "FraudFound_P"
_BASE_FEATURES = (
    "Month", "DayOfWeek", "MonthClaimed", "DayOfWeekClaimed", "VehicleCategory",
    "PastNumberOfClaims", "Days_Policy_Accident", "Days_Policy_Claim",
    "PoliceReportFiled", "WitnessPresent", "BasePolicy",
)
_CONTEXT_FEATURES = _BASE_FEATURES + (
    "PolicyType", "AccidentArea", "AgeOfVehicle", "VehiclePrice", "Deductible", "DriverRating",
    "WeekOfMonth", "WeekOfMonthClaimed",
)
_CANDIDATES = (
    ("baseline", _BASE_FEATURES, {}),
    ("context_shallow", _CONTEXT_FEATURES, {
        "max_depth": 2, "min_samples_leaf": 35, "learning_rate": 0.05, "n_estimators": 140,
    }),
    ("context_regularized", _CONTEXT_FEATURES, {
        "max_depth": 3, "min_samples_leaf": 35, "learning_rate": 0.05, "n_estimators": 180,
        "subsample": 0.8,
    }),
    ("context_interactions", _CONTEXT_FEATURES, {
        "max_depth": 4, "min_samples_leaf": 50, "learning_rate": 0.04, "n_estimators": 180,
        "subsample": 0.8,
    }),
)


def read_training_data(path: Path) -> tuple[list[dict[str, str]], list[int]]:
    features, labels = [], []
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        missing = {*_CONTEXT_FEATURES, _TARGET} - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"Missing CSV columns: {', '.join(sorted(missing))}")
        for row in reader:
            if row[_TARGET] not in {"0", "1"}:
                raise ValueError(f"Invalid fraud label at CSV line {reader.line_num}")
            features.append({name: row[name].strip() or "unknown" for name in _CONTEXT_FEATURES})
            labels.append(int(row[_TARGET]))
    return features, labels


def select_threshold(labels: list[int], scores) -> float:
    precision, recall, thresholds = precision_recall_curve(labels, scores)
    best_f1, best_threshold = -1.0, 0.5
    for p, r, threshold in zip(precision, recall, thresholds):
        f1 = 2 * p * r / (p + r) if p + r else 0.0
        if f1 >= best_f1:
            best_f1, best_threshold = f1, float(threshold)
    return best_threshold


def select_features(rows: list[dict[str, str]], features: tuple[str, ...]) -> list[dict[str, str]]:
    return [{name: row[name] for name in features} for row in rows]


def evaluate(model, validation_rows, validation_labels, test_rows, test_labels) -> dict:
    threshold = select_threshold(validation_labels, model.predict_proba(validation_rows)[:, 1])
    scores = model.predict_proba(test_rows)[:, 1]
    predictions = scores >= threshold
    precision, recall, f1, _ = precision_recall_fscore_support(
        test_labels, predictions, average="binary", zero_division=0,
    )
    return {
        "threshold_selected_on_validation": threshold,
        "test_precision": float(precision),
        "test_recall": float(recall),
        "test_f1": float(f1),
        "test_average_precision": float(average_precision_score(test_labels, scores)),
        "test_roc_auc": float(roc_auc_score(test_labels, scores)),
        "test_confusion_matrix": confusion_matrix(test_labels, predictions, labels=[0, 1]).tolist(),
    }


def train(csv_path: Path, output_dir: Path) -> dict:
    rows, labels = read_training_data(csv_path)
    train_rows, holdout_rows, train_labels, holdout_labels = train_test_split(
        rows, labels, test_size=0.30, random_state=_SEED, stratify=labels,
    )
    validation_rows, test_rows, validation_labels, test_labels = train_test_split(
        holdout_rows, holdout_labels, test_size=0.5, random_state=_SEED, stratify=holdout_labels,
    )
    folds = StratifiedKFold(n_splits=_CV_FOLDS, shuffle=True, random_state=_SEED)
    candidates = []
    for name, features, parameters in _CANDIDATES:
        model = make_pipeline(
            DictVectorizer(sparse=False),
            GradientBoostingClassifier(random_state=_SEED, **parameters),
        )
        cv = cross_validate(
            model, select_features(train_rows, features), train_labels, cv=folds,
            scoring="average_precision", return_train_score=True, error_score="raise",
        )
        stats = {
            "name": name,
            "parameters": parameters,
            "cv_train_average_precision": float(cv["train_score"].mean()),
            "cv_validation_average_precision": float(cv["test_score"].mean()),
            "cv_validation_average_precision_std": float(cv["test_score"].std()),
        }
        candidates.append((stats, features, model))

    best_cv = max(
        (stats for stats, _, _ in candidates),
        key=lambda stats: stats["cv_validation_average_precision"],
    )
    tolerance = best_cv["cv_validation_average_precision_std"] / sqrt(_CV_FOLDS)
    minimum_ap = best_cv["cv_validation_average_precision"] - tolerance
    # Candidates are ordered from reference and simplest alternative to deepest trees.
    selected, features, model = next(
        candidate for candidate in candidates
        if candidate[0]["cv_validation_average_precision"] >= minimum_ap
    )
    model.fit(select_features(train_rows, features), train_labels)
    metrics = evaluate(
        model, select_features(validation_rows, features), validation_labels,
        select_features(test_rows, features), test_labels,
    )

    _, baseline_features, baseline_model = candidates[0]
    if selected["name"] == "baseline":
        baseline_metrics = metrics
    else:
        baseline_model.fit(select_features(train_rows, baseline_features), train_labels)
        baseline_metrics = evaluate(
            baseline_model, select_features(validation_rows, baseline_features), validation_labels,
            select_features(test_rows, baseline_features), test_labels,
        )
    report = {
        "dataset": csv_path.name,
        "model": "GradientBoostingClassifier",
        "selected_candidate": selected["name"],
        "best_cv_candidate": best_cv["name"],
        "selection_minimum_cv_average_precision": minimum_ap,
        "features": list(features),
        "rows": {"train": len(train_labels), "validation": len(validation_labels), "test": len(test_labels)},
        "test_positive_rate": sum(test_labels) / len(test_labels),
        "cross_validation": [stats for stats, _, _ in candidates],
        "baseline_on_same_split": baseline_metrics,
        **metrics,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump(
        {"pipeline": model, "features": features, "threshold": metrics["threshold_selected_on_validation"]},
        output_dir / "fraud_model.joblib",
    )
    (output_dir / "fraud_metrics.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, default=_ROOT / "data/raw/fraud/fraud_oracle.csv")
    parser.add_argument("--output-dir", type=Path, default=_ROOT / "results/fraud")
    arguments = parser.parse_args()
    print(json.dumps(train(arguments.csv, arguments.output_dir), indent=2))
