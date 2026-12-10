"""Damage model (owner: AI): severity class, damage-area fraction, damage types. scikit-learn on top of embeddings."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import json

import numpy as np

from .via import SeverityBins

SEVERITIES = ["minor", "moderate", "severe"]
MAX_CLASSES = 8


def _sigmoid(z):
    return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))


@dataclass
class LinearHead:
    """A fitted scaler + linear layer stored as plain arrays: inference needs numpy only (no scikit-learn)."""
    mean: np.ndarray
    scale: np.ndarray
    coef: np.ndarray        # (n_outputs, n_features)
    intercept: np.ndarray   # (n_outputs,)

    def raw(self, X):
        return ((X - self.mean) / self.scale) @ self.coef.T + self.intercept

    def to_json(self):
        return {k: np.asarray(v).tolist() for k, v in vars(self).items()}

    @staticmethod
    def from_json(d):
        return LinearHead(*(np.asarray(d[k], dtype=float) for k in ("mean", "scale", "coef", "intercept")))


@dataclass
class VisionModel:
    embedder_name: str
    bins: SeverityBins
    severity_labels: list[str]
    sev: LinearHead
    frac: LinearHead
    class_names: list[str]
    cls: LinearHead | None
    version: str = "vericlaim-vision-1"

    def predict_features(self, X: np.ndarray) -> dict:
        z = self.sev.raw(X)
        if z.shape[1] == 1:  # binary logistic regression
            p1 = _sigmoid(z)
            proba = np.hstack([1 - p1, p1])
        else:
            e = np.exp(z - z.max(1, keepdims=True))
            proba = e / e.sum(1, keepdims=True)
        frac = np.clip(np.exp(self.frac.raw(X)[:, 0]), 0, 1)
        types = _sigmoid(self.cls.raw(X)) if self.cls is not None else np.zeros((len(X), 0))
        return {"severity": [self.severity_labels[i] for i in proba.argmax(1)], "confidence": proba.max(1),
                "fraction": frac, "type_proba": types}

    def save(self, path: Path) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        doc = {"embedder_name": self.embedder_name, "bins": {"q1": self.bins.q1, "q2": self.bins.q2},
               "severity_labels": self.severity_labels, "sev": self.sev.to_json(), "frac": self.frac.to_json(),
               "class_names": self.class_names, "cls": self.cls.to_json() if self.cls is not None else None,
               "version": self.version}
        Path(path).write_text(json.dumps(doc), encoding="utf-8")

    @staticmethod
    def load(path: Path) -> "VisionModel":
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        return VisionModel(d["embedder_name"], SeverityBins(d["bins"]["q1"], d["bins"]["q2"]), d["severity_labels"],
                           LinearHead.from_json(d["sev"]), LinearHead.from_json(d["frac"]), d["class_names"],
                           LinearHead.from_json(d["cls"]) if d["cls"] else None, d.get("version", "vericlaim-vision-1"))


def _head(pipe, per_estimator=False) -> LinearHead:
    sc, clf = pipe.steps[0][1], pipe.steps[-1][1]
    if per_estimator:  # OneVsRestClassifier of binary logistic regressions
        coef = np.vstack([e.coef_[0] for e in clf.estimators_])
        icpt = np.array([e.intercept_[0] for e in clf.estimators_])
    else:
        coef, icpt = np.atleast_2d(clf.coef_), np.atleast_1d(clf.intercept_)
    return LinearHead(sc.mean_, sc.scale_, coef, icpt)


def fit(X: np.ndarray, fractions: np.ndarray, class_sets: list[set[str]], bins: SeverityBins, embedder_name: str,
        seed: int = 0) -> VisionModel:
    from sklearn.linear_model import LogisticRegression, Ridge
    from sklearn.multiclass import OneVsRestClassifier
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import MultiLabelBinarizer, StandardScaler

    y_sev = [bins.label(f) for f in fractions]
    sev = make_pipeline(StandardScaler(), LogisticRegression(max_iter=3000, C=0.3, random_state=seed)).fit(X, y_sev)
    frac = make_pipeline(StandardScaler(), Ridge(alpha=30.0)).fit(X, np.log(np.clip(fractions, 1e-5, 1)))
    freq: dict[str, int] = {}
    for s in class_sets:
        for c in s:
            freq[c] = freq.get(c, 0) + 1
    names = [c for c, _ in sorted(freq.items(), key=lambda kv: -kv[1])[:MAX_CLASSES]]
    cls = None
    if names:
        Y = MultiLabelBinarizer(classes=names).fit_transform([s & set(names) for s in class_sets])
        keep = [j for j in range(len(names)) if 0 < Y[:, j].sum() < len(Y)]
        if keep:
            names = [names[j] for j in keep]
            cls = make_pipeline(StandardScaler(), OneVsRestClassifier(LogisticRegression(max_iter=3000, C=0.3))).fit(X, Y[:, keep])
        else:
            names = []
    return VisionModel(embedder_name, bins, [str(c) for c in sev.steps[-1][1].classes_], _head(sev), _head(frac), names,
                       _head(cls, per_estimator=True) if cls is not None else None)
