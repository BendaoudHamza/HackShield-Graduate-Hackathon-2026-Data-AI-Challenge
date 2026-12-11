"""Evaluation de l'agent images DANS LA CHAINE (complement des mAP de Ultralytics).

Sur le split test VehiDE (moitie de la validation officielle, graine 42, jamais vue a l'entrainement) :
- controle qualite : taux de photos rejetees (floue, trop petite, exposition, JPEG tronque) ;
- detection au niveau IMAGE, comme l'utilise l'arbitre : rappel "au moins un dommage detecte",
  precision / rappel / F1 par classe sur l'ensemble des classes presentes dans l'image ;
- latence CPU de l'agent complet (qualite + YOLO), moyenne et p95.

Prerequis (sur la machine qui a le dataset) :
    python -m vericlaim.vision.convert_vehide --src data/vehide --out data/vehide_yolo --mode none
Usage :
    python -m evaluation.eval_vision [--src data/vehide] [--labels data/vehide_yolo] [--limit 300]
Sortie : results/vision/eval_pipeline.json
"""
from __future__ import annotations

import argparse
import json
import math
import random
import statistics
import time
from collections import Counter
from pathlib import Path

from vericlaim.agents.image_agent import YoloDamageDetector, analyze_image, jpeg_truncated
from vericlaim.config import DATA_DIR, RESULTS_DIR
from vericlaim.vision.convert_vehide import CLASS_NAMES_FR, find_split_dirs


def p95(v: list[float]) -> float:
    s = sorted(v)
    return s[max(0, math.ceil(0.95 * len(s)) - 1)] if s else 0.0


def gt_classes(label_file: Path) -> set[str]:
    out = set()
    for line in label_file.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.add(CLASS_NAMES_FR[int(line.split()[0])])
    return out


def evaluate(src: Path, labels_root: Path, limit: int | None, seed: int = 42) -> dict:
    _, val_dir = find_split_dirs(src)["val"]
    label_files = sorted((labels_root / "labels" / "test").glob("*.txt"))
    if not label_files:
        raise SystemExit(f"Aucune etiquette dans {labels_root / 'labels' / 'test'} : lancer convert_vehide d'abord.")
    if limit and limit < len(label_files):
        label_files = random.Random(seed).sample(label_files, limit)

    index = {p.stem: p for p in val_dir.iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png")}
    detector = YoloDamageDetector()
    first = next((index[lf.stem] for lf in label_files if lf.stem in index), None)
    if first is not None:
        try:
            detector.detect(first)         # chargement / compilation du modele hors chronometre
        except Exception:
            pass
    tp, fp, fn = Counter(), Counter(), Counter()
    quality_reasons, statuses = Counter(), Counter()
    latencies, n_gt_damaged, n_hit_any, truncated, missing = [], 0, 0, 0, 0
    examples_missed = []

    for lf in label_files:
        img = index.get(lf.stem)
        if img is None:
            missing += 1
            continue
        if img.suffix.lower() in (".jpg", ".jpeg") and jpeg_truncated(img):
            truncated += 1
        gt = gt_classes(lf)
        t0 = time.perf_counter()
        res = analyze_image(img, source_ref=img.name, detector=detector)
        latencies.append((time.perf_counter() - t0) * 1000)
        statuses[res.status] += 1
        for issue in res.issues:
            quality_reasons[issue.split("(")[0].strip()] += 1
        pred = {e.attributes.get("damage_type") for e in res.evidences if e.attributes.get("damage_type")}
        if res.status != "ok":
            continue                       # photo rejetee : pas de detection (comportement voulu)
        if gt:
            n_gt_damaged += 1
            n_hit_any += bool(pred)
            if not pred and len(examples_missed) < 10:
                examples_missed.append({"image": img.name, "classes_reelles": sorted(gt)})
        for c in CLASS_NAMES_FR:
            tp[c] += c in pred and c in gt
            fp[c] += c in pred and c not in gt
            fn[c] += c in gt and c not in pred

    def prf(c):
        p = tp[c] / (tp[c] + fp[c]) if tp[c] + fp[c] else 0.0
        r = tp[c] / (tp[c] + fn[c]) if tp[c] + fn[c] else 0.0
        return {"precision": round(p, 3), "rappel": round(r, 3),
                "f1": round(2 * p * r / (p + r), 3) if p + r else 0.0, "support": tp[c] + fn[c]}

    per_class = {c: prf(c) for c in CLASS_NAMES_FR}
    TP, FP, FN = sum(tp.values()), sum(fp.values()), sum(fn.values())
    n = sum(statuses.values())
    return {
        "split": "test (moitie de la validation officielle VehiDE, seed 42)",
        "images_evaluees": n, "images_introuvables": missing,
        "jpeg_tronques": truncated,
        "statuts_agent": dict(statuses),
        "taux_rejet_qualite": round(statuses.get("low_quality", 0) / n, 3) if n else None,
        "raisons_rejet": dict(quality_reasons.most_common()),
        "rappel_au_moins_un_dommage": round(n_hit_any / n_gt_damaged, 3) if n_gt_damaged else None,
        "micro": {"precision": round(TP / (TP + FP), 3) if TP + FP else 0.0,
                  "rappel": round(TP / (TP + FN), 3) if TP + FN else 0.0},
        "par_classe_niveau_image": per_class,
        "latence_cpu_ms": {"moyenne": round(statistics.mean(latencies), 1) if latencies else None,
                           "p95": round(p95(latencies), 1)},
        "exemples_dommages_manques": examples_missed,
        "seuil_confiance": detector.conf,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", type=Path, default=DATA_DIR / "vehide")
    ap.add_argument("--labels", type=Path, default=DATA_DIR / "vehide_yolo")
    ap.add_argument("--limit", type=int, default=None, help="nombre d'images tirees au hasard (defaut : toutes)")
    args = ap.parse_args(argv)
    rep = evaluate(args.src, args.labels, args.limit)
    out = RESULTS_DIR / "vision" / "eval_pipeline.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in rep.items() if k not in ("par_classe_niveau_image", "exemples_dommages_manques")},
                     indent=2, ensure_ascii=False))
    print(f"Ecrit : {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
