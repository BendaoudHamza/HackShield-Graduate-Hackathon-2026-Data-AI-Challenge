"""Train a YOLO damage detector on the converted VehiDE dataset.

Prerequisites: CUDA torch installed in .venv (docs/install-gpu.md) and
`python training/vehide_to_yolo.py` already run.

Examples (from the repo root):
    .venv\\Scripts\\python training/train_yolo.py
    .venv\\Scripts\\python training/train_yolo.py --epochs 1 --fraction 0.1 --name smoke
"""

from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DATA_YAML = REPO_ROOT / "training" / "data.yaml"
PROJECT_DIR = REPO_ROOT / "runs" / "vehide"


def parse_args() -> argparse.Namespace:
    """Command-line options."""
    ap = argparse.ArgumentParser(description="Train YOLO on VehiDE")
    ap.add_argument("--model", default="yolo11s.pt", help="pretrained weights or model yaml")
    ap.add_argument("--epochs", type=int, default=40)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--fraction", type=float, default=1.0, help="fraction of the train split to use")
    ap.add_argument("--name", default="yolo11s", help="run name under runs/vehide/")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--imgsz", type=int, default=640, help="training image size (multiple of 32)")
    return ap.parse_args()


def main() -> None:
    """Fine-tune YOLO on the converted VehiDE dataset."""
    args = parse_args()
    os.chdir(REPO_ROOT)  # data.yaml `path` is relative to the repo root

    import torch
    from ultralytics import YOLO

    if not torch.cuda.is_available():
        raise SystemExit("CUDA is not available in this interpreter; see docs/install-gpu.md")
    if not DATA_YAML.exists():
        raise SystemExit("training/data.yaml not found; run training/vehide_to_yolo.py first")

    print(f"torch {torch.__version__} (CUDA {torch.version.cuda}) on {torch.cuda.get_device_name(0)}")
    model = YOLO(args.model)
    t0 = time.perf_counter()
    model.train(
        data=str(DATA_YAML),
        epochs=args.epochs,
        patience=10,
        imgsz=args.imgsz,
        batch=args.batch,
        device=0,
        amp=True,
        workers=args.workers,
        cache=False,
        seed=42,
        deterministic=True,
        fraction=args.fraction,
        project=str(PROJECT_DIR),
        name=args.name,
    )
    elapsed = time.perf_counter() - t0

    trainer = model.trainer
    epochs_done = (trainer.epoch + 1) if trainer is not None else args.epochs
    summary = {
        "model": args.model,
        "epochs_requested": args.epochs,
        "epochs_completed": epochs_done,
        "batch": args.batch,
        "imgsz": args.imgsz,
        "fraction": args.fraction,
        "wall_time_s": round(elapsed, 1),
        "wall_time_per_epoch_s": round(elapsed / max(epochs_done, 1), 1),
        "peak_gpu_mem_allocated_gb": round(torch.cuda.max_memory_allocated() / 1e9, 2),
        "peak_gpu_mem_reserved_gb": round(torch.cuda.max_memory_reserved() / 1e9, 2),
        "save_dir": str(trainer.save_dir) if trainer is not None else None,
    }
    if trainer is not None:
        Path(trainer.save_dir, "run_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
