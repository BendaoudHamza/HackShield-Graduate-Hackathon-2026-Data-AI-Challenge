"""Evaluation finale du modele de vision sur le split officiel de VALIDATION VehiDE.

A lancer UNE SEULE FOIS, apres avoir commite et pousse le modele gele (models/vehide_head.*).
Aucun reglage n'est fait ici : seuil et hyperparametres viennent du split "tune" (train).

Mesures :
- zone endommagee / saine (decoupes) : ROC-AUC, precision, rappel, F1 ;
- type de dommage (7 classes, decoupes annotees) : exactitude, macro-F1, F1 par classe, confusion ;
- niveau photo : rappel sur les photos VehiDE (toutes endommagees) et faux positifs sur des zones
  saines traitees comme des photos (VehiDE ne contient aucune photo sans dommage) ;
- types presents par photo (multi-etiquettes) : F1 micro / macro ;
- latence par photo sur CPU.

Usage : python scripts/eval_vehide.py [--images 2324]
Sorties : results/vision/vehide_val_metrics.json + results/vision/vehide_val_report.md
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import statistics
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from vericlaim.vision_vehide import (CLASS_EN, CLASSES_VI, Backbone, VehideDamageModel, grid_boxes,  # noqa: E402
                                     load_resized, training_crops)

VEHIDE = ROOT / "data" / "vehide"
MODEL = ROOT / "models" / "vehide_head"
OUT = ROOT / "results" / "vision"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prf(tp, fp, fn):
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return round(p, 4), round(r, 4), round(2 * p * r / (p + r), 4) if p + r else 0.0


def main() -> None:
    from sklearn.metrics import confusion_matrix, f1_score, roc_auc_score

    ap = argparse.ArgumentParser()
    ap.add_argument("--images", type=int, default=0, help="0 = toutes les images de validation")
    ap.add_argument("--threads", type=int, default=8)
    ap.add_argument("--tag", default="", help="suffixe des fichiers de sortie (ex. v2) pour ne pas ecraser un passage publie")
    args = ap.parse_args()
    suffix = f"_{args.tag}" if args.tag else ""

    annos = json.loads((VEHIDE / "0Val_via_annos.json").read_text("utf-8"))
    names = sorted(annos)
    if args.images:
        random.Random(0).shuffle(names)
        names = names[: args.images]
    bb = Backbone(threads=args.threads)
    model = VehideDamageModel(MODEL, backbone=bb)
    th = model.threshold
    rng = random.Random(3)
    img_dir = VEHIDE / "validation" / "validation"

    P, Y, N = [], [], []
    img_scores, img_labels_true, img_labels_pred, clean_scores = [], [], [], []
    t0 = time.time()
    for k, name in enumerate(names, 1):
        try:
            img, scale = load_resized(img_dir / name)
        except Exception:
            continue
        regions = annos[name]["regions"]
        pos, labels, neg = training_crops(img, scale, regions, rng)
        if pos:
            P.append(bb.embed(pos)); Y += labels
        if neg:
            N.append(bb.embed(neg))
        a = model.analyse(img)
        img_scores.append(a["score"])
        img_labels_pred.append(set(a["labels"]) if a["damaged"] else set())
        img_labels_true.append({CLASS_EN[r["class"]] for r in regions if r.get("class") in CLASSES_VI})
        if neg:
            clean_scores.append(model.analyse(neg[0])["score"])
        if k % 250 == 0:
            print(f"  {k}/{len(names)} ({time.time() - t0:.0f} s)", flush=True)
    P, N, Y = np.concatenate(P), np.concatenate(N), np.array(Y)

    # zones endommagees / saines
    s_p, s_n = model.damage.proba_binary(P), model.damage.proba_binary(N)
    y = np.r_[np.ones(len(s_p)), np.zeros(len(s_n))]
    s = np.r_[s_p, s_n]
    pp, pr, pf = prf(int((s_p >= 0.5).sum()), int((s_n >= 0.5).sum()), int((s_p < 0.5).sum()))
    patch = {"n_damaged": len(s_p), "n_clean": len(s_n), "roc_auc": round(float(roc_auc_score(y, s)), 4),
             "precision@0.5": pp, "recall@0.5": pr, "f1@0.5": pf}

    # type de dommage
    yp = model.dtype.proba_multi(P).argmax(axis=1)
    f1_cls = f1_score(Y, yp, average=None, labels=range(len(CLASSES_VI)))
    typ = {"n": len(Y), "accuracy": round(float((yp == Y).mean()), 4),
           "macro_f1": round(float(f1_score(Y, yp, average="macro")), 4),
           "per_class_f1": {CLASS_EN[c]: round(float(f), 4) for c, f in zip(CLASSES_VI, f1_cls)},
           "confusion": confusion_matrix(Y, yp, labels=range(len(CLASSES_VI))).tolist(),
           "majority_baseline_accuracy": round(float(np.bincount(Y).max() / len(Y)), 4)}

    # niveau photo
    img_scores, clean_scores = np.array(img_scores), np.array(clean_scores)
    tp, fn = int((img_scores >= th).sum()), int((img_scores < th).sum())
    fp, tn = int((clean_scores >= th).sum()), int((clean_scores < th).sum())
    ip, ir, if1 = prf(tp, fp, fn)
    image = {"threshold_from_tune": th, "damaged_photos": len(img_scores), "clean_region_pseudo_photos": len(clean_scores),
             "tp": tp, "fn": fn, "fp": fp, "tn": tn, "recall": ir, "precision": ip, "f1": if1,
             "false_positive_rate_clean": round(fp / (fp + tn), 4) if fp + tn else None}

    # types presents par photo (multi-etiquettes)
    classes = [CLASS_EN[c] for c in CLASSES_VI]
    per = {}
    TP = FP = FN = 0
    for c in classes:
        t = sum(c in a and c in b for a, b in zip(img_labels_true, img_labels_pred))
        f_p = sum(c not in a and c in b for a, b in zip(img_labels_true, img_labels_pred))
        f_n = sum(c in a and c not in b for a, b in zip(img_labels_true, img_labels_pred))
        TP, FP, FN = TP + t, FP + f_p, FN + f_n
        per[c] = prf(t, f_p, f_n)[2]
    multilabel = {"micro_f1": prf(TP, FP, FN)[2], "macro_f1": round(statistics.mean(per.values()), 4),
                  "per_class_f1": per}

    # latence (chemin complet : lecture + 14 zones + tetes)
    lat = []
    for name in names[:60]:
        t1 = time.perf_counter()
        model.predict(str(img_dir / name))
        lat.append((time.perf_counter() - t1) * 1000)
    lat.sort()

    metrics = {
        "split": "VehiDE validation officielle (0Val_via_annos.json)", "images": len(img_scores),
        "model_files_sha256": {"npz": sha(MODEL.with_suffix(".npz")), "json": sha(MODEL.with_suffix(".json"))},
        "model_meta": {k: v for k, v in model.meta.items() if k != "selection_table_tune"},
        "aggregation": model.aggregation, "patch_damage": patch, "damage_type": typ, "photo_level": image,
        "photo_multilabel_types": multilabel,
        "latency_ms_per_photo_cpu": {"mean": round(statistics.mean(lat), 1), "p95": round(lat[int(0.95 * (len(lat) - 1))], 1)},
        "total_eval_s": round(time.time() - t0),
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"vehide_val{suffix}_metrics.json").write_text(json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8")

    L = ["# Modele de vision VehiDE - evaluation sur la validation officielle", "",
         f"{len(img_scores)} photos de validation VehiDE, jamais utilisees pour l'apprentissage ni le reglage. "
         f"Modele gele (SHA-256 npz `{metrics['model_files_sha256']['npz'][:16]}...`).", "",
         "## Zones endommagees / saines (decoupes)", "",
         f"ROC-AUC **{patch['roc_auc']}** ; au seuil 0.5 : precision {pp}, rappel {pr}, F1 {pf} "
         f"({patch['n_damaged']} zones endommagees, {patch['n_clean']} zones saines).", "",
         "## Type de dommage (7 classes)", "",
         f"Exactitude **{typ['accuracy']}** (reference classe majoritaire : {typ['majority_baseline_accuracy']}) ; "
         f"macro-F1 **{typ['macro_f1']}**.", "", "| Classe | F1 |", "| --- | ---: |"]
    L += [f"| {c} | {f} |" for c, f in typ["per_class_f1"].items()]
    L += ["", "Matrice de confusion (lignes = vrai, colonnes = predit ; ordre : " + ", ".join(classes) + ") :", "",
          "| vrai \\ predit | " + " | ".join(classes) + " |", "| --- |" + " ---: |" * len(classes)]
    L += [f"| {classes[i]} | " + " | ".join(map(str, row)) + " |" for i, row in enumerate(typ["confusion"])]
    L += ["", "## Niveau photo", "",
          f"Seuil {th} (choisi sur le split tune). Rappel sur les photos endommagees : **{ir}** ({tp}/{tp + fn}). "
          f"Faux positifs sur des zones saines presentees comme des photos : **{image['false_positive_rate_clean']}** "
          f"({fp}/{fp + tn}). Precision {ip}, F1 {if1}.", "",
          "Limite : VehiDE ne contient aucune photo de vehicule intact. Le taux de faux positifs est donc mesure "
          "sur des zones saines decoupees, ce qui est une approximation.", "",
          "## Types presents par photo (multi-etiquettes)", "",
          f"F1 micro **{multilabel['micro_f1']}**, macro **{multilabel['macro_f1']}**.", "",
          "| Classe | F1 |", "| --- | ---: |"]
    L += [f"| {c} | {f} |" for c, f in per.items()]
    L += ["", "## Exploitation", "",
          f"Latence CPU par photo : moyenne {metrics['latency_ms_per_photo_cpu']['mean']} ms, "
          f"p95 {metrics['latency_ms_per_photo_cpu']['p95']} ms (lecture + 14 zones + classifieurs, 8 threads, sans GPU)."]
    (OUT / f"vehide_val{suffix}_report.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(json.dumps({k: metrics[k] for k in ("patch_damage", "photo_level", "photo_multilabel_types",
                                               "latency_ms_per_photo_cpu")}, indent=1))
    print("type:", {k: typ[k] for k in ("accuracy", "macro_f1", "majority_baseline_accuracy")})


if __name__ == "__main__":
    main()
