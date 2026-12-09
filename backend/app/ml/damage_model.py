"""Chargeur du classifieur de dommages (artefact joblib).

L'artefact contient : pipeline sklearn, métadonnées d'entraînement
(dataset, métriques) et version des features. Si l'artefact est absent,
l'agent image retombe sur la détection par marqueurs + heuristiques, et
la limite est journalisée honnêtement.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import joblib

from app.config import settings
from app.ml.damage_features import FEATURE_DIM

DAMAGE_TYPES = ("none", "scratch", "dent", "crack", "glass_break", "multiple")
SEVERITY_LEVELS = ("none", "light", "moderate", "severe")


@dataclass
class DamageModelBundle:
    pipeline: Any
    meta: dict[str, Any] = field(default_factory=dict)
    damage_types: tuple[str, ...] = DAMAGE_TYPES
    severity_levels: tuple[str, ...] = SEVERITY_LEVELS


_bundle: DamageModelBundle | None = None


def load_damage_model() -> DamageModelBundle | None:
    """Charge (une fois) l'artefact du classifieur de dommages."""
    global _bundle
    if _bundle is not None:
        return _bundle
    path = Path(settings.ml_artifacts_dir) / "damage_classifier.joblib"
    if not path.exists():
        return None
    payload = joblib.load(path)
    _bundle = DamageModelBundle(
        pipeline=payload["pipeline"],
        meta=payload.get("meta", {}),
        damage_types=tuple(payload.get("damage_types", DAMAGE_TYPES)),
        severity_levels=tuple(payload.get("severity_levels", SEVERITY_LEVELS)),
    )
    return _bundle


def damage_model_info() -> dict[str, Any]:
    """Métadonnées exposées à l'UI/rapport (dataset, métriques)."""
    bundle = load_damage_model()
    if bundle is None:
        path = Path(settings.ml_artifacts_dir) / "damage_classifier.joblib"
        return {"loaded": False, "reason": f"artefact absent : {path}"}
    meta = dict(bundle.meta)
    meta_path = Path(settings.ml_artifacts_dir) / "damage_classifier_meta.json"
    if meta_path.exists():
        try:
            meta.update(json.loads(meta_path.read_text(encoding="utf-8")))
        except json.JSONDecodeError:  # pragma: no cover
            pass
    meta["loaded"] = True
    return meta


def predict_damage(img_bgr: Any) -> dict[str, Any] | None:
    """Prédiction (type de dommage + gravité + confidences) sur une photo."""
    from app.ml.damage_features import extract_features

    bundle = load_damage_model()
    if bundle is None:
        return None
    feats = extract_features(img_bgr).reshape(1, -1)
    clf = bundle.pipeline
    proba_type = clf["type"].predict_proba(feats)[0]
    proba_sev = clf["severity"].predict_proba(feats)[0]
    idx_type = int(proba_type.argmax())
    idx_sev = int(proba_sev.argmax())
    return {
        "damage_type": bundle.damage_types[idx_type],
        "damage_type_confidence": float(proba_type[idx_type]),
        "severity": bundle.severity_levels[idx_sev],
        "severity_confidence": float(proba_sev[idx_sev]),
        "probabilities": {
            "type": {bundle.damage_types[i]: float(p) for i, p in enumerate(proba_type)},
            "severity": {bundle.severity_levels[i]: float(p) for i, p in enumerate(proba_sev)},
        },
    }
