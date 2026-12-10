"""Learned fraud-risk second opinion with TabPFN (Prior Labs, tabular foundation model).

TabPFN v2 classifier (models/tabpfn/tabpfn-v2-classifier.ckpt, ~29 MB, runs on CPU in < 1 s) is
fitted in-context on a labelled table of past dossiers and returns P(fraud) for the new one.

HONESTY NOTE: AXA's historical fraud labels are not available in the hackathon, so the training
table (data/fraud-training/synthetic_fraud_cases.csv, built by eval/build_fraud_training.py) is
SYNTHETIC: 600 dossiers drawn from a documented generative model (signal rates for fraudulent vs
legitimate files + 5 % label noise). Swap in a real labelled table with the same columns and the
model is retrained automatically - no code change.

The rule-based noisy-OR score (fraud.py) stays the primary, explainable score: TabPFN can only ADD
one cited signal ("ml_fraud_probability") when its probability is >= 0.5, never remove one, and a
missing piece of evidence is never a feature that raises the risk (clause C-03).
Fallback when TabPFN or its weights are missing: scikit-learn gradient boosting on the same table.
"""
from __future__ import annotations

import csv
import os
import threading
from pathlib import Path
from typing import Any

import numpy as np

from .config import DATA_DIR, MODELS_DIR

TABPFN_CKPT = Path(os.environ.get("VERICLAIM_TABPFN_CKPT", MODELS_DIR / "tabpfn" / "tabpfn-v2-classifier.ckpt"))
TRAIN_CSV = DATA_DIR / "fraud-training" / "synthetic_fraud_cases.csv"

# The model never sees raw documents: only counts and flags derived from the consistency
# findings. That keeps it explainable (each feature is a finding you can open) and lets the
# same table format come from any insurer's history.
FEATURES = ["n_contradiction_high", "n_contradiction_medium", "n_contradiction_low", "amount_mismatch",
            "date_anomaly", "zone_mismatch", "vehicle_mismatch", "document_rejected", "severity_mismatch",
            "narrative_cue", "n_quality_issues"]
FEATURES_FR = {"n_contradiction_high": "contradictions fortes", "n_contradiction_medium": "contradictions moyennes",
               "n_contradiction_low": "indices faibles", "amount_mismatch": "montant incoherent",
               "date_anomaly": "date anormale (devis avant accident...)", "zone_mismatch": "zone de choc incoherente",
               "vehicle_mismatch": "vehicule / identite different", "document_rejected": "document rejete",
               "severity_mismatch": "gravite incoherente", "narrative_cue": "indice dans le recit",
               "n_quality_issues": "problemes de qualite"}


# ------------------------------------------------------------------ features
def features(findings: list[dict[str, Any]]) -> dict[str, float]:
    # Several finding codes map to the same feature on purpose (e.g. the cross-document checks
    # verif_fin_* and the simple amount_mismatch are the same fact seen by two agents): the
    # flag is set once, so one fact is not counted twice.
    f = dict.fromkeys(FEATURES, 0.0)
    for x in findings:
        code, sev, kind = x.get("code", ""), x.get("severity"), x.get("kind")
        if kind == "contradiction":
            key = {"high": "n_contradiction_high", "medium": "n_contradiction_medium"}.get(sev, "n_contradiction_low")
            f[key] += 1
        elif kind == "quality":
            f["n_quality_issues"] += 1
        if "amount" in code or code in ("verif_fin_02", "verif_fin_03", "verif_fin_04", "verif_fin_06"):
            f["amount_mismatch"] = 1
        if code == "audio_date_mismatch":
            f["date_anomaly"] = 1
        if code == "audio_zone_mismatch":
            f["zone_mismatch"] += 1
        if "estimate_before" in code or code in ("verif_dat_03", "verif_dat_05", "verif_dat_07"):
            f["date_anomaly"] = 1
        if "zone_mismatch" in code or code in ("verif_dev_04", "verif_dev_05", "verif_vis_02", "verif_vis_03",
                                              "declared_damage_not_visible"):
            f["zone_mismatch"] += 1
        if "vehicle_mismatch" in code or code.startswith("verif_idn") or code == "photo_reused":
            f["vehicle_mismatch"] = 1
        if code in ("document_rejected", "verif_dev_01", "verif_con_01", "verif_dev_06", "verif_con_06"):
            f["document_rejected"] = 1
        if code == "severity_mismatch":
            f["severity_mismatch"] = 1
        if code == "narrative_cue":
            f["narrative_cue"] = 1
    return f


# ------------------------------------------------------------------ synthetic training table
def synthetic_table(n: int = 600, seed: int = 2026) -> tuple[np.ndarray, np.ndarray]:
    """Documented generative model (rates for fraudulent vs legitimate dossiers)."""
    # 25 % fraud is far above real life (a few %) but gives the model enough positive examples
    # in 600 rows; the rates below say "how often this signal shows up in a fraudulent vs a
    # legitimate file" (e.g. amount mismatch 55 % vs 8 %).
    rng = np.random.default_rng(seed)
    y = (rng.random(n) < 0.25).astype(int)
    rows = []
    for yi in y:
        p = (lambda a, b: a if yi else b)
        amount = rng.random() < p(0.55, 0.08)
        date = rng.random() < p(0.35, 0.03)
        zone = rng.poisson(p(0.9, 0.10))
        veh = rng.random() < p(0.30, 0.03)
        rej = rng.random() < p(0.20, 0.05)
        sevm = rng.random() < p(0.35, 0.08)
        narr = rng.random() < p(0.30, 0.10)
        qual = rng.poisson(p(0.5, 0.45))
        amount_high = amount and rng.random() < 0.5
        hi = int(amount_high) + int(date) + int(veh) + int(rej)
        med = int(amount and not amount_high) + int(zone) + int(sevm)
        low = int(narr)
        rows.append([hi, med, low, int(amount), int(date), int(zone), int(veh), int(rej), int(sevm), int(narr), qual])
    # 5 % label noise: real fraud labels are never clean (undetected frauds, contested files).
    flip = rng.random(n) < 0.05
    y = np.where(flip, 1 - y, y)
    return np.asarray(rows, dtype=float), y


def write_table(path: Path = TRAIN_CSV) -> Path:
    X, y = synthetic_table()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(FEATURES + ["is_fraud"])
        for row, label in zip(X, y):
            w.writerow([int(v) for v in row] + [int(label)])
    return path


def load_table(path: Path = TRAIN_CSV) -> tuple[np.ndarray, np.ndarray, str]:
    if path.exists():
        with path.open(encoding="utf-8") as fh:
            r = list(csv.DictReader(fh))
        if r and all(k in r[0] for k in FEATURES + ["is_fraud"]):
            X = np.asarray([[float(row[k]) for k in FEATURES] for row in r])
            return X, np.asarray([int(row["is_fraud"]) for row in r]), str(path.name)
    X, y = synthetic_table()
    return X, y, "synthetic (in memory)"


# ------------------------------------------------------------------ model
class FraudModel:
    # Fitted lazily at the first prediction and shared by all requests of the web server; the
    # lock avoids two requests fitting TabPFN in parallel at startup.
    _lock = threading.Lock()

    def __init__(self):
        self.model = None
        self.name = None
        self.error = None
        self.n_train = 0
        self.source = None

    def _fit(self):
        if self.model is not None or self.error:
            return
        with self._lock:
            if self.model is not None or self.error:
                return
            X, y, self.source = load_table()
            self.n_train = len(y)
            if TABPFN_CKPT.exists() and os.environ.get("VERICLAIM_TABPFN", "auto") != "off":
                try:
                    os.environ.setdefault("TABPFN_NO_BROWSER", "1")
                    from tabpfn import TabPFNClassifier

                    # n_estimators=4: 4 shuffled views of the table averaged; enough for 11 features
                    # and keeps a CPU prediction well under a second.
                    m = TabPFNClassifier(model_path=str(TABPFN_CKPT), device="cpu", n_estimators=4,
                                         ignore_pretraining_limits=True, random_state=0)
                    m.fit(X, y)
                    self.model, self.name = m, "TabPFN v2 (Prior Labs, local CPU)"
                    return
                except Exception as exc:  # noqa: BLE001
                    self.error = f"TabPFN : {type(exc).__name__}: {exc}"
            try:
                from sklearn.ensemble import HistGradientBoostingClassifier

                m = HistGradientBoostingClassifier(max_depth=3, max_iter=150, random_state=0).fit(X, y)
                self.model = m
                self.name = "GradientBoosting (repli : poids TabPFN absents)"
                self.error = None
            except Exception as exc:  # noqa: BLE001
                self.error = (self.error or "") + f" ; sklearn : {exc}"

    def status(self) -> dict[str, Any]:
        return {"tabpfn_weights": TABPFN_CKPT.exists(), "model": self.name, "error": self.error,
                "n_train": self.n_train, "training_table": self.source}

    def predict(self, findings: list[dict[str, Any]]) -> dict[str, Any] | None:
        try:
            self._fit()
        except Exception as exc:  # noqa: BLE001
            self.error = str(exc)
        if self.model is None:
            return None
        feats = features(findings)
        x = np.asarray([[feats[k] for k in FEATURES]], dtype=float)
        p = float(self.model.predict_proba(x)[0][1])
        active = {FEATURES_FR[k]: v for k, v in feats.items() if v}
        return {"probability": round(p, 4), "model": self.name, "n_train": self.n_train,
                "training_table": self.source, "features": feats, "active_features": active}


_MODEL: FraudModel | None = None


def get_model() -> FraudModel:
    global _MODEL
    if _MODEL is None:
        _MODEL = FraudModel()
    return _MODEL
