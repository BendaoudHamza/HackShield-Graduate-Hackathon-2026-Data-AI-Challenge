"""VehiDE preparation: class mapping, frozen evaluation splits, YOLO-seg export.

Dataset: https://www.kaggle.com/datasets/hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection
Stored locally under data/vehide/ (git-ignored). Never committed.

Observed layout (2026-12-09):
  data/vehide/image/image/*.jpg              11 621 images  (0Train_via_annos.json)
  data/vehide/validation/validation/*.jpg     2 324 images  (0Val_via_annos.json)
  annotation: {filename: {"name", "regions": [{"all_x": [...], "all_y": [...], "class": str}]}}

Splits (seeded, reproducible):
  * dev  : sampled from the official TRAIN annotations -> calibration (thresholds, prompts)
  * test : sampled from the official VALIDATION annotations -> final metrics only
  The two never overlap (different source files), and test is never used for tuning.

Usage:
  python -m backend.multimodal.vision.vehide splits --dev 150 --test 300
  python -m backend.multimodal.vision.vehide yolo   # export YOLO-seg labels for fine-tuning
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from PIL import Image

from backend.multimodal.contracts import REPO_ROOT

ROOT = REPO_ROOT / "data" / "vehide"
TRAIN_JSON = ROOT / "0Train_via_annos.json"
VAL_JSON = ROOT / "0Val_via_annos.json"
TRAIN_DIR = ROOT / "image" / "image"
VAL_DIR = ROOT / "validation" / "validation"
SPLITS_FILE = REPO_ROOT / "results" / "multimodal" / "vehide_splits.json"
SEED = 20261209

# Vietnamese label -> normalised label. Translation of the original labels is our
# interpretation (VehiDE paper/page), documented in docs/multimodal.
CLASS_MAP: dict[str, dict[str, str]] = {
    "tray_son": {"en": "scratch", "fr": "rayure"},            # tray son  : paint scratch
    "mop_lom": {"en": "dent", "fr": "bosse"},                 # mop lom   : dent
    "rach": {"en": "crack", "fr": "fissure"},                 # rach      : tear / crack
    "mat_bo_phan": {"en": "missing_part", "fr": "piece manquante"},  # mat bo phan : missing part
    "be_den": {"en": "broken_lamp", "fr": "phare casse"},     # be den    : broken light
    "thung": {"en": "puncture", "fr": "perforation"},         # thung     : hole / puncture
    "vo_kinh": {"en": "broken_glass", "fr": "bris de verre"}, # vo kinh   : broken glass
}
CLASS_IDS = {k: i for i, k in enumerate(CLASS_MAP)}


def load_annotations(split: str) -> dict[str, Any]:
    path = TRAIN_JSON if split == "train" else VAL_JSON
    if not path.exists():
        raise FileNotFoundError(f"{path} absent: telecharger VehiDE (voir data/vehide/README.md).")
    return json.loads(path.read_text(encoding="utf-8"))


def image_path(split: str, name: str) -> Path:
    return (TRAIN_DIR if split == "train" else VAL_DIR) / name


def regions(entry: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for r in entry.get("regions", []):
        xs, ys, cls = r.get("all_x"), r.get("all_y"), r.get("class")
        if not xs or not ys or len(xs) != len(ys) or len(xs) < 3 or cls not in CLASS_MAP:
            continue
        out.append({"class": cls, "points": list(zip(xs, ys))})
    return out


def make_splits(n_dev: int, n_test: int, seed: int = SEED) -> dict[str, Any]:
    rng = random.Random(seed)
    train = sorted(load_annotations("train"))
    val = sorted(load_annotations("val"))
    dev = sorted(rng.sample(train, min(n_dev, len(train))))
    test = sorted(rng.sample(val, min(n_test, len(val))))
    return {
        "dataset": "VehiDE (Kaggle hendrichscullen)",
        "seed": seed,
        "protocol": "dev from official train (calibration only); test from official validation (final metrics only)",
        "dev": dev,
        "test": test,
    }


def stats() -> dict[str, Any]:
    out: dict[str, Any] = {}
    for split in ("train", "val"):
        ann = load_annotations(split)
        c = Counter(r["class"] for e in ann.values() for r in regions(e))
        out[split] = {"images": len(ann), "instances": sum(c.values()), "classes": dict(c.most_common())}
    return out


def export_yolo(dest: Path) -> dict[str, int]:
    """Write YOLO-seg labels (class x1 y1 x2 y2 ... normalised) and a dataset yaml."""
    counts: dict[str, int] = {}
    for split, sub in (("train", "train"), ("val", "val")):
        ann = load_annotations(split)
        lbl_dir = dest / "labels" / sub
        lbl_dir.mkdir(parents=True, exist_ok=True)
        n = 0
        for name, entry in ann.items():
            img = image_path(split, name)
            if not img.exists():
                continue
            with Image.open(img) as im:
                w, h = im.size
            lines = []
            for r in regions(entry):
                pts = " ".join(f"{min(max(x / w, 0), 1):.6f} {min(max(y / h, 0), 1):.6f}" for x, y in r["points"])
                lines.append(f"{CLASS_IDS[r['class']]} {pts}")
            (lbl_dir / (Path(name).stem + ".txt")).write_text("\n".join(lines), encoding="utf-8")
            n += 1
        counts[sub] = n
    names = "\n".join(f"  {i}: {CLASS_MAP[k]['en']}" for k, i in CLASS_IDS.items())
    (dest / "vehide-seg.yaml").write_text(
        f"# images: point train/val to the original VehiDE folders on the training machine\n"
        f"path: {dest.as_posix()}\ntrain: images/train\nval: images/val\nnames:\n{names}\n",
        encoding="utf-8",
    )
    return counts


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("splits")
    sp.add_argument("--dev", type=int, default=150)
    sp.add_argument("--test", type=int, default=300)
    sub.add_parser("stats")
    yp = sub.add_parser("yolo")
    yp.add_argument("--dest", type=Path, default=ROOT / "derived" / "yolo")
    args = ap.parse_args(argv)
    if args.cmd == "splits":
        splits = make_splits(args.dev, args.test)
        SPLITS_FILE.parent.mkdir(parents=True, exist_ok=True)
        SPLITS_FILE.write_text(json.dumps(splits, indent=2), encoding="utf-8")
        print(f"dev={len(splits['dev'])} test={len(splits['test'])} -> {SPLITS_FILE.relative_to(REPO_ROOT)}")
    elif args.cmd == "stats":
        print(json.dumps(stats(), indent=2))
    else:
        print(export_yolo(args.dest))
    return 0


if __name__ == "__main__":
    sys.exit(main())
