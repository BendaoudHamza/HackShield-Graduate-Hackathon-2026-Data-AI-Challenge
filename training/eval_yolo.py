"""Evaluate a trained YOLO run on the held-out TEST split and export artefacts.

Writes results/vision/test_metrics.json, copies training/eval plots and sample
predictions into results/vision/, and copies best.pt to models/damage_yolo11s.pt.

Example (from the repo root):
    .venv\\Scripts\\python training/eval_yolo.py --run runs/vehide/yolo11s
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DATA_YAML = REPO_ROOT / "training" / "data.yaml"
DEFAULT_IMGSZ = 640


def parse_args() -> argparse.Namespace:
    """Command-line options."""
    ap = argparse.ArgumentParser(description="Evaluate YOLO on the VehiDE test split")
    ap.add_argument("--run", type=Path, default=Path("runs/vehide/yolo11s"), help="training run directory")
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--out", type=Path, default=Path("results/vision"))
    ap.add_argument("--model-out", type=Path, default=Path("models/damage_yolo11s.pt"))
    ap.add_argument("--samples", type=int, default=3, help="number of prediction sample images to copy")
    ap.add_argument("--imgsz", type=int, default=None, help="override; default: the run's args.yaml imgsz")
    return ap.parse_args()


def read_run_imgsz(run_dir: Path, default: int = DEFAULT_IMGSZ) -> int:
    """Return `imgsz` from the run's args.yaml (written by ultralytics at train time), else `default`.

    Parsed with a regex so it needs neither ultralytics nor PyYAML. A list value (`[640, 640]`
    or a block list) uses its first element.
    """
    args_file = Path(run_dir) / "args.yaml"
    try:
        text = args_file.read_text(encoding="utf-8")
    except OSError:
        return default
    m = re.search(r"^imgsz:[ \t]*(?:\[\s*|\n[ \t]*-[ \t]*)?(\d+)", text, re.MULTILINE)
    return int(m.group(1)) if m else default


def main() -> None:
    """Evaluate the trained weights on the test split and write results/vision/test_metrics.json."""
    args = parse_args()
    os.chdir(REPO_ROOT)

    import torch
    import ultralytics
    from ultralytics import YOLO

    run_dir = args.run.resolve()
    weights = run_dir / "weights" / "best.pt"
    if not weights.exists():
        raise SystemExit(f"{weights} not found")
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    imgsz = args.imgsz or read_run_imgsz(run_dir)
    print(f"evaluating at imgsz={imgsz}" + (" (override)" if args.imgsz else " (from args.yaml)"))

    model = YOLO(str(weights))
    m = model.val(
        data=str(DATA_YAML),
        split="test",
        imgsz=imgsz,
        batch=args.batch,
        device=0 if torch.cuda.is_available() else "cpu",
        plots=True,
        project=str(run_dir.parent),
        name=f"{run_dir.name}_test",
        exist_ok=True,
    )
    test_dir = Path(m.save_dir)

    names = model.names
    per_class = {}
    for i, cid in enumerate(m.box.ap_class_index):
        p, r, ap50, ap = m.box.class_result(i)
        per_class[names[int(cid)]] = {
            "precision": round(float(p), 4),
            "recall": round(float(r), 4),
            "ap50": round(float(ap50), 4),
            "ap50_95": round(float(ap), 4),
        }

    metrics = {
        "split": "test",
        "dataset": "VehiDE (official val file, seeded 50% test half; see training/vehide_to_yolo.py)",
        "weights": str(weights.relative_to(REPO_ROOT)) if weights.is_relative_to(REPO_ROOT) else str(weights),
        "imgsz": imgsz,
        "mAP50": round(float(m.box.map50), 4),
        "mAP50_95": round(float(m.box.map), 4),
        "precision": round(float(m.box.mp), 4),
        "recall": round(float(m.box.mr), 4),
        "per_class": per_class,
        "speed_ms_per_image": {k: round(float(v), 2) for k, v in m.speed.items()},
        "ultralytics": ultralytics.__version__,
        "torch": torch.__version__,
        "device": torch.cuda.get_device_name(0) if torch.cuda.is_available() else "cpu",
        "evaluated_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    (out / "test_metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")

    copied = []
    for src in [run_dir / "results.csv", run_dir / "results.png", run_dir / "run_summary.json"]:
        if src.exists():
            shutil.copy2(src, out / src.name)
            copied.append(src.name)
    test_plots = ["confusion_matrix.png", "confusion_matrix_normalized.png"]
    for pattern in ("*PR_curve.png", "*F1_curve.png"):
        test_plots += [p.name for p in test_dir.glob(pattern)]
    for name in test_plots:
        if (test_dir / name).exists():
            shutil.copy2(test_dir / name, out / f"test_{name}")
            copied.append(f"test_{name}")
    for kind in ("pred", "labels"):
        for p in sorted(test_dir.glob(f"val_batch*_{kind}.jpg"))[: args.samples]:
            shutil.copy2(p, out / f"test_{p.name}")
            copied.append(f"test_{p.name}")

    model_out = args.model_out.resolve()
    model_out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(weights, model_out)

    print(json.dumps({k: metrics[k] for k in ("mAP50", "mAP50_95", "precision", "recall")}, indent=2))
    print(f"per-class AP50: { {k: v['ap50'] for k, v in per_class.items()} }")
    print(f"copied to {out}: {copied}")
    print(f"weights copied to {model_out}")


if __name__ == "__main__":
    main()
