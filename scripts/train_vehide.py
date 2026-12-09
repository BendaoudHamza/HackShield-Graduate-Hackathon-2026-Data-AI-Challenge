"""Entrainement du modele de vision sur VehiDE (split TRAIN uniquement).

Protocole anti-fuite :
- le split officiel de validation VehiDE (0Val_via_annos.json) n'est JAMAIS lu ici ;
- le split train est coupe par image : 85 % "fit" (apprentissage), 15 % "tune" (choix de C et du seuil) ;
- graines fixes, sous-echantillon documente (contrainte CPU).

Usage : python scripts/train_vehide.py [--images 4500]
Sorties : models/vehide_head.npz + models/vehide_head.json (+ cache local ignore par Git).
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from vericlaim.vision_vehide import (CLASS_EN, CLASSES_VI, MODEL_NAME, Backbone, LinearHead,  # noqa: E402
                                     grid_boxes, load_resized, save_heads, training_crops)

VEHIDE = ROOT / "data" / "vehide"
CACHE = VEHIDE / "cache"
OUT = ROOT / "models" / "vehide_head"


def extract(backbone: Backbone, names: list[str], annos: dict, img_dir: Path, seed: int, with_grid: bool):
    """Retourne les caracteristiques des decoupes positives/negatives (+ grilles si demande)."""
    rng = random.Random(seed)
    P, Y, N, G, GN = [], [], [], [], []
    t0 = time.time()
    for k, name in enumerate(names, 1):
        try:
            img, scale = load_resized(img_dir / name)
        except Exception:
            continue
        pos, labels, neg = training_crops(img, scale, annos[name]["regions"], rng)
        if pos:
            P.append(backbone.embed(pos))
            Y += labels
        if neg:
            N.append(backbone.embed(neg))
        if with_grid:
            G.append(backbone.embed([img.crop(b) for b in grid_boxes(*img.size)]).astype(np.float16))
            for c in neg[:1]:  # une zone saine traitee comme une "photo sans dommage"
                GN.append(backbone.embed([c.crop(b) for b in grid_boxes(*c.size)]).astype(np.float16))
        if k % 250 == 0:
            print(f"  {k}/{len(names)} images ({time.time() - t0:.0f} s)", flush=True)
    return (np.concatenate(P), np.array(Y), np.concatenate(N),
            np.stack(G) if G else None, np.stack(GN) if GN else None)


def f1_at(scores_pos: np.ndarray, scores_neg: np.ndarray, th: float) -> tuple[float, float, float]:
    tp, fn = (scores_pos >= th).sum(), (scores_pos < th).sum()
    fp = (scores_neg >= th).sum()
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return p, r, (2 * p * r / (p + r) if p + r else 0.0)


def main() -> None:
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import f1_score, roc_auc_score
    from sklearn.preprocessing import StandardScaler

    ap = argparse.ArgumentParser()
    ap.add_argument("--images", type=int, default=4500, help="images du split train utilisees (contrainte CPU)")
    ap.add_argument("--threads", type=int, default=8)
    args = ap.parse_args()

    annos = json.loads((VEHIDE / "0Train_via_annos.json").read_text("utf-8"))
    names = sorted(annos)
    random.Random(0).shuffle(names)
    names = names[: args.images]
    cut = int(0.85 * len(names))
    fit_names, tune_names = names[:cut], names[cut:]
    print(f"train VehiDE : {len(annos)} images ; utilisees {len(names)} -> fit {len(fit_names)} / tune {len(tune_names)}")

    CACHE.mkdir(parents=True, exist_ok=True)
    cache = CACHE / f"train_{args.images}.npz"
    t0 = time.time()
    if cache.exists():
        z = np.load(cache)
        Pf, Yf, Nf, Pt, Yt, Nt, Gt, GNt = (z[k] for k in ("Pf", "Yf", "Nf", "Pt", "Yt", "Nt", "Gt", "GNt"))
        print("caracteristiques chargees depuis le cache")
    else:
        bb = Backbone(threads=args.threads)
        print("extraction fit...")
        Pf, Yf, Nf, _, _ = extract(bb, fit_names, annos, VEHIDE / "image" / "image", seed=1, with_grid=False)
        print("extraction tune...")
        Pt, Yt, Nt, Gt, GNt = extract(bb, tune_names, annos, VEHIDE / "image" / "image", seed=2, with_grid=True)
        np.savez_compressed(cache, Pf=Pf, Yf=Yf, Nf=Nf, Pt=Pt, Yt=Yt, Nt=Nt, Gt=Gt, GNt=GNt)
    t_extract = time.time() - t0
    print(f"fit : {len(Pf)} positifs / {len(Nf)} negatifs ; tune : {len(Pt)} / {len(Nt)} ; extraction {t_extract:.0f} s")

    # ---------------------------------------------------------------- (a) dommage / pas de dommage
    Xf = np.concatenate([Pf, Nf]); yf = np.r_[np.ones(len(Pf)), np.zeros(len(Nf))]
    Xt = np.concatenate([Pt, Nt]); yt = np.r_[np.ones(len(Pt)), np.zeros(len(Nt))]
    sc_d = StandardScaler().fit(Xf)
    best = None
    for C in (0.01, 0.1, 1.0):
        clf = LogisticRegression(C=C, max_iter=3000, class_weight="balanced").fit(sc_d.transform(Xf), yf)
        auc = roc_auc_score(yt, clf.predict_proba(sc_d.transform(Xt))[:, 1])
        print(f"  dommage C={C}: AUC tune {auc:.4f}")
        if best is None or auc > best[0]:
            best = (auc, C, clf)
    auc_d, C_d, clf_d = best
    head_d = LinearHead.from_sklearn(sc_d, clf_d)

    # ---------------------------------------------------------------- (b) type de dommage
    sc_t = StandardScaler().fit(Pf)
    best = None
    for C in (0.01, 0.1, 1.0):
        clf = LogisticRegression(C=C, max_iter=3000, class_weight="balanced").fit(sc_t.transform(Pf), Yf)
        f1 = f1_score(Yt, clf.predict(sc_t.transform(Pt)), average="macro")
        print(f"  type C={C}: macro-F1 tune {f1:.4f}")
        if best is None or f1 > best[0]:
            best = (f1, C, clf)
    f1_t, C_t, clf_t = best
    head_t = LinearHead.from_sklearn(sc_t, clf_t)

    # ---------------------------------------------------------------- seuil image (sur tune)
    s_pos = np.array([head_d.proba_binary(g.astype(np.float32)).max() for g in Gt])
    s_neg = np.array([head_d.proba_binary(g.astype(np.float32)).max() for g in GNt])
    grid = [round(x, 2) for x in np.arange(0.30, 0.96, 0.01)]
    scores = [(f1_at(s_pos, s_neg, th), th) for th in grid]
    (p_im, r_im, f_im), th = max(scores, key=lambda s: (s[0][2], s[1]))
    print(f"seuil image choisi sur tune : {th} (P {p_im:.3f} R {r_im:.3f} F1 {f_im:.3f})")

    meta = {
        "model": MODEL_NAME, "backbone": "torchvision mobilenet_v3_large IMAGENET1K_V2 (fige)",
        "classes_vi": CLASSES_VI, "classes_en": [CLASS_EN[c] for c in CLASSES_VI],
        "image_threshold": th,
        "training": {"vehide_split": "train (0Train_via_annos.json) uniquement", "images_used": len(names),
                     "fit_images": len(fit_names), "tune_images": len(tune_names), "shuffle_seed": 0,
                     "fit_positive_crops": int(len(Pf)), "fit_negative_crops": int(len(Nf)),
                     "C_damage": C_d, "C_type": C_t, "feature_extraction_s": round(t_extract)},
        "tune_metrics": {"damage_patch_auc": round(float(auc_d), 4), "type_macro_f1": round(float(f1_t), 4),
                         "image_precision": round(float(p_im), 4), "image_recall": round(float(r_im), 4),
                         "image_f1": round(float(f_im), 4)},
    }
    OUT.parent.mkdir(exist_ok=True)
    save_heads(OUT, head_d, head_t, meta)
    print(f"-> {OUT.with_suffix('.npz').relative_to(ROOT)} ; {OUT.with_suffix('.json').relative_to(ROOT)}")


if __name__ == "__main__":
    main()
