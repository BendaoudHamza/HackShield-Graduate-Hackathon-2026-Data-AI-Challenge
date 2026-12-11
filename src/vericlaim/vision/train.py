"""Train + evaluate the damage model on VehiDE (owner: AI).

python -m vericlaim.vision.train --inspect                      # what did the parser find? (run this first)
python -m vericlaim.vision.train --n-train 3000 --n-val 1000     # real run, color-texture embedder (CPU, ~minutes)
python -m vericlaim.vision.train --embedder resnet18 ...        # stronger, needs: pip install torch torchvision
python -m vericlaim.vision.train --synthetic                    # smoke test on a procedural mini-VehiDE (NOT real data)
Outputs: models/vision.json, results/vision/vehide_metrics.json
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

import numpy as np
from sklearn.metrics import confusion_matrix, f1_score

from .features import get_embedder
from .model import SEVERITIES, fit
from .via import attach_sizes, build_image_index, fit_bins, load_via

ROOT = Path(__file__).resolve().parents[3]


def load_split(json_path: Path, index, n: int, seed: int):
    annos = [a for a in load_via(json_path) if a.regions and a.filename in index]
    random.Random(seed).shuffle(annos)
    return attach_sizes(annos[:n], index)


def evaluate(model, annos, index, embedder) -> dict:
    paths = [index[a.filename] for a in annos]
    X = embedder.embed_many(paths)
    out = model.predict_features(X)
    y_true = np.array([model.bins.label(a.damage_fraction) for a in annos])
    y_pred = np.array(out["severity"])
    conf = out["confidence"]
    maj = Counter(y_true).most_common(1)[0][1] / len(y_true)
    true_f = np.array([a.damage_fraction for a in annos])
    lt, lp = np.log(np.clip(true_f, 1e-5, 1)), np.log(np.clip(out["fraction"], 1e-5, 1))
    res = {
        "n_val": len(annos),
        "severity_accuracy": round(float((y_true == y_pred).mean()), 4),
        "severity_macro_f1": round(float(f1_score(y_true, y_pred, average="macro")), 4),
        "majority_baseline_accuracy": round(float(maj), 4),
        "severity_confusion": {"labels": SEVERITIES, "matrix": confusion_matrix(y_true, y_pred, labels=SEVERITIES).tolist()},
        "damage_fraction_log_pearson": round(float(np.corrcoef(lt, lp)[0, 1]), 4),
        "damage_fraction_mae_pct_points": round(float(np.abs(true_f - out["fraction"]).mean() * 100), 3),
        "selective_accuracy": [{"min_confidence": t, "coverage": round(float((conf >= t).mean()), 3),
                                "accuracy": round(float((y_true[conf >= t] == y_pred[conf >= t]).mean()), 4) if (conf >= t).any() else None}
                               for t in (0.4, 0.5, 0.6, 0.7, 0.8)],
        "mean_confidence": round(float(conf.mean()), 3),
        "severity_bins_fraction": {"minor<": round(model.bins.q1, 5), "moderate<": round(model.bins.q2, 5)},
    }
    if model.cls is not None and model.class_names:
        from sklearn.preprocessing import MultiLabelBinarizer
        Yt = MultiLabelBinarizer(classes=model.class_names).fit_transform([a.classes & set(model.class_names) for a in annos])
        Yp = (out["type_proba"] >= 0.5).astype(int)
        res["damage_type_f1"] = {"micro": round(float(f1_score(Yt, Yp, average="micro", zero_division=0)), 4),
                                 "per_class": {c: round(float(f1_score(Yt[:, j], Yp[:, j], zero_division=0)), 4)
                                               for j, c in enumerate(model.class_names)}}
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--vehide", default=str(ROOT / "data" / "vehide"))
    ap.add_argument("--train-json", default="0Train_via_annos.json")
    ap.add_argument("--val-json", default="0Val_via_annos.json")
    ap.add_argument("--image-dir", default=None, help="default: <vehide>/image")
    ap.add_argument("--n-train", type=int, default=3000)
    ap.add_argument("--n-val", type=int, default=1000)
    ap.add_argument("--embedder", default="color-texture-v1", choices=["color-texture-v1", "resnet18", "resnet18-ft"])
    ap.add_argument("--out", default=str(ROOT / "models" / "vision.json"))
    ap.add_argument("--metrics-out", default=str(ROOT / "results" / "vision" / "vehide_metrics.json"))
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--inspect", action="store_true")
    ap.add_argument("--synthetic", action="store_true", help="procedural mini-dataset, smoke test only")
    a = ap.parse_args()

    tmp = None
    if a.synthetic:
        from .synth import make_mini_vehide
        tmp = tempfile.TemporaryDirectory()
        root = make_mini_vehide(Path(tmp.name))
        a.out, a.metrics_out = str(Path(tmp.name) / "vision.json"), str(Path(tmp.name) / "metrics.json")
        print("SYNTHETIC mini-VehiDE (not real data): smoke test only")
    else:
        root = Path(a.vehide)
    img_dir = Path(a.image_dir) if a.image_dir else root / "image"
    if not img_dir.exists() or not (root / a.train_json).exists():
        print(f"VehiDE not found under {root}. Expected {img_dir} and {root / a.train_json}.\n"
              "Download it (see data/vehide/README.md), or run with --synthetic for a smoke test.")
        return 2
    index = build_image_index(img_dir)
    print(f"{len(index)} image files indexed under {img_dir}")
    if a.inspect:
        for js in (a.train_json, a.val_json):
            p = root / js
            if not p.exists():
                print(js, "-> MISSING")
                continue
            annos = load_via(p)
            have = [x for x in annos if x.filename in index]
            cls = Counter(c for x in annos for c in x.classes)
            print(f"{js}: {len(annos)} annotated images, {len(have)} with a file on disk, "
                  f"{sum(len(x.regions) for x in annos)} regions; classes: {dict(cls.most_common(12))}")
            if annos:
                print("  example:", annos[0].filename, [(r.cls, round(r.area_px)) for r in annos[0].regions][:4])
        return 0

    t0 = time.time()
    emb = get_embedder(a.embedder)
    tr = load_split(root / a.train_json, index, a.n_train, a.seed)
    va = load_split(root / a.val_json, index, a.n_val, a.seed)
    if len(tr) < 30 or len(va) < 10:
        print(f"Too few usable images (train={len(tr)}, val={len(va)}). Run --inspect and check paths/filenames.")
        return 2
    print(f"embedding {len(tr)} train + {len(va)} val images with {emb.name} ...")
    bins = fit_bins([x.damage_fraction for x in tr])
    Xtr = emb.embed_many([index[x.filename] for x in tr])
    model = fit(Xtr, np.array([x.damage_fraction for x in tr]), [x.classes for x in tr], bins, emb.name, a.seed)
    metrics = evaluate(model, va, index, emb)
    metrics.update({"n_train": len(tr), "embedder": emb.name, "seconds": round(time.time() - t0, 1),
                    "dataset": "SYNTHETIC mini-VehiDE (not real)" if a.synthetic else "VehiDE (Kaggle, Apache-2.0)"})
    model.save(Path(a.out))
    Path(a.metrics_out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.metrics_out).write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in metrics.items() if k not in ("severity_confusion", "selective_accuracy")}, indent=2))
    print("selective accuracy (confidence >= t):", metrics["selective_accuracy"])
    print("saved", a.out, "and", a.metrics_out)
    if tmp:
        tmp.cleanup()
    return 0


if __name__ == "__main__":
    sys.exit(main())
