"""Modele de vision VehiDE v2 : negatifs et positifs a l'echelle de la grille d'inference.

Constat sur v1 (mesure sur le split tune, avant toute nouvelle evaluation) : le modele apprend
sur des decoupes de la taille d'un dommage, mais juge a l'inference les 14 zones d'une grille
(image entiere, 2x2, 3x3), bien plus grandes. Changer seulement la regle d'agregation ne fait
que deplacer le compromis rappel / fausses alertes (AUC photo ~0.84 pour toutes les regles).

v2 ajoute a l'apprentissage les zones de la grille des photos FIT :
- zone avec moins de 2 % de pixels endommages -> exemple "sain" ;
- zone avec au moins 15 % de pixels endommages -> exemple "endommage" ;
- zones intermediaires ignorees (ambigues).

Protocole anti-fuite (identique a v1) :
- seul le split train VehiDE est lu, avec la meme coupe fit / tune (graine 0) ;
- C, la regle d'agregation et le seuil sont choisis sur tune uniquement ;
- objectif fixe AVANT toute evaluation : taux de fausses alertes <= 15 % sur les pseudo-photos
  saines de tune, en maximisant le rappel (une fausse alerte peut maintenant soutenir une
  acceptation automatique quand la vue de la photo est declaree) ;
- le split officiel de validation n'est pas lu ici.

Usage : python scripts/train_vehide_v2.py
Sorties : models/vehide_head.npz/.json (v2) ; v1 conserve sous models/vehide_head_v1.*
"""

from __future__ import annotations

import argparse
import json
import random
import shutil
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from vericlaim.vision_vehide import (AGGREGATIONS, CLASS_EN, CLASSES_VI, MODEL_NAME, Backbone,  # noqa: E402
                                     LinearHead, damage_mask, grid_boxes, load_resized, save_heads)

VEHIDE = ROOT / "data" / "vehide"
CACHE = VEHIDE / "cache"
OUT = ROOT / "models" / "vehide_head"
CLEAN_MAX, DAMAGED_MIN = 0.02, 0.15
TARGET_FPR = 0.15


def split_names(annos: dict, n: int = 11621) -> tuple[list[str], list[str]]:
    names = sorted(annos)
    random.Random(0).shuffle(names)
    names = names[:n]
    cut = int(0.85 * len(names))
    return names[:cut], names[cut:]


def cell_fractions(img_size, scale, regions) -> np.ndarray:
    mask = np.asarray(damage_mask(regions, img_size, scale)) > 0
    return np.array([mask[y0:y1, x0:x1].mean() if (x1 > x0 and y1 > y0) else 0.0
                     for x0, y0, x1, y1 in grid_boxes(*img_size)], dtype=np.float32)


def extract_fit_grids(names, annos, img_dir, threads) -> tuple[np.ndarray, np.ndarray]:
    cache = CACHE / "grid_fit.npz"
    if cache.exists():
        z = np.load(cache)
        return z["G"], z["F"]
    bb = Backbone(threads=threads)
    G, F = [], []
    t0 = time.time()
    for k, name in enumerate(names, 1):
        try:
            img, scale = load_resized(img_dir / name)
        except Exception:
            continue
        G.append(bb.embed([img.crop(b) for b in grid_boxes(*img.size)]).astype(np.float16))
        F.append(cell_fractions(img.size, scale, annos[name]["regions"]))
        if k % 500 == 0:
            print(f"  grilles fit {k}/{len(names)} ({time.time() - t0:.0f} s)", flush=True)
    G, F = np.stack(G), np.stack(F)
    np.savez_compressed(cache, G=G, F=F)
    return G, F


def tune_fractions(names, annos, img_dir) -> np.ndarray:
    cache = CACHE / "grid_tune_fractions.npy"
    if cache.exists():
        return np.load(cache)
    F = []
    for name in names:
        try:
            img, scale = load_resized(img_dir / name)
        except Exception:
            continue
        F.append(cell_fractions(img.size, scale, annos[name]["regions"]))
    F = np.stack(F)
    np.save(cache, F)
    return F


def main() -> None:
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import f1_score, roc_auc_score
    from sklearn.preprocessing import StandardScaler

    ap = argparse.ArgumentParser()
    ap.add_argument("--threads", type=int, default=8)
    ap.add_argument("--extract-only", action="store_true")
    args = ap.parse_args()

    annos = json.loads((VEHIDE / "0Train_via_annos.json").read_text("utf-8"))
    fit_names, tune_names = split_names(annos)
    img_dir = VEHIDE / "image" / "image"
    t0 = time.time()
    Gf, Ff = extract_fit_grids(fit_names, annos, img_dir, args.threads)
    print(f"grilles fit : {Gf.shape} ({time.time() - t0:.0f} s)")
    if args.extract_only:
        return
    Ft = tune_fractions(tune_names, annos, img_dir)

    z = np.load(CACHE / "train_11621.npz")
    Pf, Yf, Nf, Pt, Yt, Nt, Gt, GNt = (z[k] for k in ("Pf", "Yf", "Nf", "Pt", "Yt", "Nt", "Gt", "GNt"))
    assert len(Gt) == len(Ft), (len(Gt), len(Ft))

    cells_f = Gf.reshape(-1, Gf.shape[-1]).astype(np.float32)
    fr_f = Ff.reshape(-1)
    cneg, cpos = cells_f[fr_f < CLEAN_MAX], cells_f[fr_f >= DAMAGED_MIN]
    print(f"zones de grille fit : {len(cpos)} endommagees / {len(cneg)} saines (ambigues ignorees)")

    # ---- tete dommage : decoupes v1 + zones de grille
    Xf = np.concatenate([Pf, cpos, Nf, cneg]).astype(np.float32)
    yf = np.r_[np.ones(len(Pf) + len(cpos)), np.zeros(len(Nf) + len(cneg))]
    cells_t = Gt.reshape(-1, Gt.shape[-1]).astype(np.float32)
    fr_t = Ft.reshape(-1)
    Xt = np.concatenate([Pt, cells_t[fr_t >= DAMAGED_MIN], Nt, cells_t[fr_t < CLEAN_MAX]]).astype(np.float32)
    yt = np.r_[np.ones(len(Pt) + int((fr_t >= DAMAGED_MIN).sum())), np.zeros(len(Nt) + int((fr_t < CLEAN_MAX).sum()))]
    sc_d = StandardScaler().fit(Xf)
    best = None
    for C in (0.003, 0.01, 0.03):
        clf = LogisticRegression(C=C, max_iter=4000, class_weight="balanced").fit(sc_d.transform(Xf), yf)
        auc = roc_auc_score(yt, clf.predict_proba(sc_d.transform(Xt))[:, 1])
        print(f"  dommage C={C}: AUC tune (decoupes + zones) {auc:.4f}")
        if best is None or auc > best[0]:
            best = (auc, C, clf)
    auc_d, C_d, clf_d = best
    head_d = LinearHead.from_sklearn(sc_d, clf_d)

    # ---- tete type : inchangee dans son principe (decoupes annotees)
    sc_t = StandardScaler().fit(Pf)
    clf_t = LogisticRegression(C=0.01, max_iter=3000, class_weight="balanced").fit(sc_t.transform(Pf), Yf)
    f1_t = f1_score(Yt, clf_t.predict(sc_t.transform(Pt)), average="macro")
    head_t = LinearHead.from_sklearn(sc_t, clf_t)

    # v1 conservee pour la reproductibilite des resultats deja publies
    V1 = OUT.with_name("vehide_head_v1")
    for ext in (".npz", ".json"):
        if not V1.with_suffix(ext).exists():
            shutil.copy(OUT.with_suffix(ext), V1.with_suffix(ext))
    zv1 = np.load(V1.with_suffix(".npz"))
    head_d_v1 = LinearHead(zv1["d_mean"], zv1["d_scale"], zv1["d_coef"], zv1["d_int"])
    head_t_v1 = LinearHead(zv1["t_mean"], zv1["t_scale"], zv1["t_coef"], zv1["t_int"])

    # ---- tetes candidates x regle d'agregation x seuil, choisis sur tune :
    #      FPR <= 15 % sur les pseudo-photos saines, rappel maximal (critere fixe avant mesure)
    candidates = {"v1-decoupes": (head_d_v1, head_t_v1), "v2-decoupes+grille": (head_d, head_t)}
    choices, table = [], []
    for cname, (hd, _) in candidates.items():
        S_pos = np.stack([hd.proba_binary(g.astype(np.float32)) for g in Gt])
        S_neg = np.stack([hd.proba_binary(g.astype(np.float32)) for g in GNt])
        for rule, fn in AGGREGATIONS.items():
            sp, sn = fn(S_pos), fn(S_neg)
            th = float(np.quantile(sn, 1 - TARGET_FPR))
            th = round(min(0.99, max(0.5, th)) + 0.005, 3)  # arrondi prudent vers le haut
            rec, fpr = float((sp >= th).mean()), float((sn >= th).mean())
            auc_img = roc_auc_score(np.r_[np.ones(len(sp)), np.zeros(len(sn))], np.r_[sp, sn])
            print(f"  {cname:20s} regle {rule:8s} : seuil {th:.3f} rappel {rec:.3f} FPR {fpr:.3f} AUC photo {auc_img:.3f}")
            table.append({"heads": cname, "aggregation": rule, "threshold": th, "recall": round(rec, 4),
                          "fpr": round(fpr, 4), "auc": round(float(auc_img), 4)})
            if fpr <= TARGET_FPR:
                choices.append((rec, -fpr, cname, rule, th, fpr, auc_img))
    rec, _, cname, rule, th, fpr, auc_img = max(choices)
    head_d, head_t = candidates[cname]
    print(f"retenu sur tune : tetes {cname}, regle {rule}, seuil {th} (rappel {rec:.3f}, FPR {fpr:.3f})")

    meta = {
        "model": MODEL_NAME, "version": 2, "heads": cname, "selection_table_tune": table,
        "backbone": "torchvision mobilenet_v3_large IMAGENET1K_V2 (fige)",
        "classes_vi": CLASSES_VI, "classes_en": [CLASS_EN[c] for c in CLASSES_VI],
        "image_threshold": th, "aggregation": rule,
        "training": {"vehide_split": "train (0Train_via_annos.json) uniquement", "fit_images": len(fit_names),
                     "tune_images": len(tune_names), "shuffle_seed": 0, "target_fpr_tune": TARGET_FPR,
                     "selection": "tetes x regle x seuil choisis sur tune : FPR <= 15 %, rappel maximal"},
        "v2_candidate": {"fit_positive": int(len(Pf) + len(cpos)), "fit_negative": int(len(Nf) + len(cneg)),
                         "grid_cells_clean_max_fraction": CLEAN_MAX, "grid_cells_damaged_min_fraction": DAMAGED_MIN,
                         "C_damage": C_d, "damage_auc_tune_crops_and_cells": round(float(auc_d), 4)},
        "tune_metrics": {"type_macro_f1": round(float(f1_t), 4), "image_recall": round(rec, 4),
                         "image_fpr_clean": round(fpr, 4), "image_auc": round(float(auc_img), 4)},
    }
    if cname.startswith("v1"):
        meta["v1_training"] = json.loads(V1.with_suffix(".json").read_text("utf-8"))["training"]
    save_heads(OUT, head_d, head_t, meta)
    print(json.dumps(meta["tune_metrics"], indent=1))


if __name__ == "__main__":
    main()
