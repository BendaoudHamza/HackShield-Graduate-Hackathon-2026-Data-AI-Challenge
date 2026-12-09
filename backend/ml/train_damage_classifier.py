"""Entraînement du classifieur de dommages (type + gravité).

Deux sources de données, par priorité :
  1. VehiDE (data/vehide/image/ + *_via_annos.json) — dataset recommandé
     par le hackathon, licence Apache 2.0. Les annotations VIA fournissent
     boîtes englobantes et catégories de dommage ; la gravité est dérivée
     de l'aire relative de la boîte (documenté).
  2. Générateur synthétique local (generate_synthetic_damage_images.py)
     — jeu de secours reproductible, explicitement étiqueté synthétique.

Modèles : RandomForest sur les caractéristiques CV + HOG partagées avec
l'inférence (app/ml/damage_features.py) — deux têtes : type de dommage
et gravité. Métriques de validation sauvegardées avec l'artefact.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2
import joblib
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, classification_report
from sklearn.model_selection import cross_val_score
from sklearn.multioutput import MultiOutputClassifier
from sklearn.pipeline import Pipeline

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "backend"))

from app.ml.damage_features import extract_features  # noqa: E402

ARTIFACTS = Path(__file__).resolve().parent / "artifacts"
SYNTH_DIR = Path(__file__).resolve().parent / "data" / "synthetic-damage-images"
VEHIDE_DIR = REPO / "data" / "vehide"

SEVERITY_MAP = [(0.004, "light"), (0.03, "moderate"), (float("inf"), "severe")]
TYPE_ALIASES = {
    "dent": "dent", "scratch": "scratch", "crack": "crack",
    "glass": "glass_break", "glass break": "glass_break", "glass_break": "glass_break",
    "tire flap": "multiple", "lamp break": "multiple", "tire_flap": "multiple",
    "lamp_break": "multiple", "severe rust": "multiple", "multiple": "multiple",
}


def severity_from_ratio(ratio: float) -> str:
    for threshold, level in SEVERITY_MAP:
        if ratio <= threshold:
            return level
    return "severe"


def load_vehide() -> tuple[list[np.ndarray], list[str], list[str], str]:
    """Charge VehiDE si présent : crops annotés (image + type + gravité)."""
    annos = sorted(VEHIDE_DIR.glob("*via_annos.json"))
    img_dir = VEHIDE_DIR / "image"
    if not annos or not img_dir.exists():
        return [], [], [], ""
    images, types, severities = [], [], []
    loaded = 0
    with open(annos[0], encoding="utf-8") as fh:
        data = json.load(fh)
    for meta in data.values():
        path = img_dir / meta.get("filename", "")
        if not path.exists():
            continue
        img = cv2.imread(str(path))
        if img is None:
            continue
        H, W = img.shape[:2]
        for region in meta.get("regions", [])[:6]:
            sa = region.get("shape_attributes", {})
            ra = region.get("region_attributes", {})
            try:
                x, y = int(sa["x"]), int(sa["y"])
                w, h = int(sa["width"]), int(sa["height"])
            except (KeyError, TypeError, ValueError):
                continue
            damage_label = ""
            attrs = ra.get("damage") or ra.get("type") or ra.get("class") or {}
            damage_label = str(attrs.get("damage") if isinstance(attrs, dict) else attrs)
            if not damage_label:
                damage_label = str(ra.get("damage_type", ra.get("category", "")))
            damage_label = TYPE_ALIASES.get(damage_label.strip().lower(), "")
            if not damage_label or w <= 2 or h <= 2:
                continue
            crop = img[max(0, y):min(H, y + h), max(0, x):min(W, x + w)]
            if crop.size == 0:
                continue
            crop = cv2.resize(crop, (256, 256))
            images.append(crop)
            types.append(damage_label)
            severities.append(severity_from_ratio((w * h) / max(H * W, 1)))
            loaded += 1
    return images, types, severities, f"VehiDE ({loaded} instances annotées)"


def load_synthetic() -> tuple[list[np.ndarray], list[str], list[str], str]:
    """Charge le jeu synthétique généré localement."""
    images, types, severities = [], [], []
    n = 0
    for split in ("train", "val"):
        d = SYNTH_DIR / split
        labels = d / "labels.json"
        if not labels.exists():
            continue
        for lab in json.loads(labels.read_text(encoding="utf-8")):
            img = cv2.imread(str(d / lab["file"]))
            if img is None:
                continue
            images.append(img)
            types.append(lab["damage_type"])
            severities.append(lab["severity"])
            n += 1
    return images, types, severities, f"générateur synthétique local ({n} images)"


def featurize(images: list[np.ndarray]) -> np.ndarray:
    return np.vstack([extract_features(img) for img in images])


def main() -> None:
    print("Recherche de données d'entraînement…")
    images, types, severities, source = load_vehide()
    if not images:
        print("VehiDE absent — utilisation du générateur synthétique local.")
        if not (SYNTH_DIR / "train").exists():
            from ml.generate_synthetic_damage_images import generate

            generate()
        images, types, severities, source = load_synthetic()
    print(f"Source : {source} | échantillons : {len(images)}")

    X = featurize(images)
    y_type = np.array(types)
    y_sev = np.array(severities)
    print(f"Features : {X.shape} | types : {sorted(set(types))} | gravités : {sorted(set(severities))}")

    clf_type = RandomForestClassifier(
        n_estimators=260, max_depth=22, min_samples_leaf=2,
        class_weight="balanced", random_state=42, n_jobs=-1,
    )
    clf_sev = RandomForestClassifier(
        n_estimators=260, max_depth=22, min_samples_leaf=2,
        class_weight="balanced", random_state=42, n_jobs=-1,
    )

    # Validation croisée honnête (5 folds) — jamais de métrique inventée
    acc_type = float(cross_val_score(clf_type, X, y_type, cv=5, n_jobs=-1).mean())
    acc_sev = float(cross_val_score(clf_sev, X, y_sev, cv=5, n_jobs=-1).mean())
    print(f"CV 5-fold — accuracy type : {acc_type:.3f} | accuracy gravité : {acc_sev:.3f}")

    clf_type.fit(X, y_type)
    clf_sev.fit(X, y_sev)
    report_type = classification_report(y_type, clf_type.predict(X), output_dict=True,
                                        zero_division=0)
    report_sev = classification_report(y_sev, clf_sev.predict(X), output_dict=True,
                                       zero_division=0)

    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    joblib.dump({
        "pipeline": {"type": clf_type, "severity": clf_sev},
        # L'ordre des étiquettes DOIT venir de classes_ : predict_proba
        # renvoie les probabilités dans cet ordre exact.
        "damage_types": [str(c) for c in clf_type.classes_],
        "severity_levels": [str(c) for c in clf_sev.classes_],
        "meta": {
            "dataset": source,
            "n_samples": len(images),
            "cv_accuracy_type": round(acc_type, 4),
            "cv_accuracy_severity": round(acc_sev, 4),
            "feature_dim": int(X.shape[1]),
        },
    }, ARTIFACTS / "damage_classifier.joblib")

    (ARTIFACTS / "damage_classifier_meta.json").write_text(json.dumps({
        "dataset": source,
        "n_samples": len(images),
        "cv5_accuracy_type": round(acc_type, 4),
        "cv5_accuracy_severity": round(acc_sev, 4),
        "train_report_type": report_type,
        "train_report_severity": report_sev,
        "note": (
            "Si la source est le générateur synthétique, les métriques "
            "caractérisent UNIQUEMENT ce jeu synthétique : elles ne "
            "préjugent pas des performances sur photographies réelles. "
            "Télécharger VehiDE puis relancer ce script pour des métriques "
            "sur données réelles licenciées."
        ),
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Artefacts : {ARTIFACTS / 'damage_classifier.joblib'}")


if __name__ == "__main__":
    sys.exit(main())
