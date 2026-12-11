"""Fine-tune a YOLO detector on the converted VehiDE dataset.

Weights are written to ``models/`` (gitignored) and never committed. The script is
CPU-friendly: the dataset subset and epoch count are arguments.

Usage:
    python scripts/train_damage_model.py --epochs 12 --imgsz 320 --batch 16
"""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", default="/tmp/vehide-yolo/data.yaml")
    parser.add_argument("--weights", default="yolo11n.pt")
    parser.add_argument("--epochs", type=int, default=12)
    parser.add_argument("--imgsz", type=int, default=320)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--project", default="models/runs")
    parser.add_argument("--name", default="vehide-damage")
    parser.add_argument(
        "--model-out", default="models/vehide_damage_yolo11n.pt"
    )
    args = parser.parse_args()

    from ultralytics import YOLO

    model = YOLO(args.weights)
    model.train(
        data=args.data,
        epochs=args.epochs,
        imgsz=args.imgsz,
        batch=args.batch,
        workers=args.workers,
        device=args.device,
        project=args.project,
        name=args.name,
        exist_ok=True,
        plots=False,
        verbose=True,
    )
    best = Path(args.project) / args.name / "weights" / "best.pt"
    target = Path(args.model_out)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(best, target)
    metrics = model.val(
        data=args.data,
        imgsz=args.imgsz,
        device=args.device,
        verbose=True,
    )
    print(f"model written to {target}")
    print(f"mAP50: {metrics.box.map50:.4f}")
    print(f"mAP50-95: {metrics.box.map:.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
