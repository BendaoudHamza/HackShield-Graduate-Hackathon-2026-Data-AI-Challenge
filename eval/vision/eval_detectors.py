"""Evaluate damage detectors on the held-out VehiDE test split and write comparable metrics.

Compares, with identical data and settings:
  - the fine-tuned detector (best.pt from our training run)
  - a zero-shot open-vocabulary baseline (YOLO-World), prompted with the dataset's English class names

Usage:
  python eval_detectors.py --data /kaggle/working/vehide_yolo/data.yaml \
      --finetuned /kaggle/working/runs/vehide_yolo26s/weights/best.pt --out /kaggle/working/export
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path


def _yaml_names(data_yaml: Path) -> list[str]:
    names, in_names = [], False
    for line in data_yaml.read_text(encoding="utf-8").splitlines():
        if line.startswith("names:"):
            in_names = True
            continue
        if in_names and line.startswith("  ") and ":" in line:
            names.append(line.split(":", 1)[1].strip())
        elif in_names:
            break
    return names


def _summarise(metrics, names: list[str], wall_s: float) -> dict:
    box = metrics.box
    idx = list(getattr(box, "ap_class_index", range(len(names))))
    ap50 = list(getattr(box, "ap50", []))
    ap = list(getattr(box, "ap", []))
    per_class = []
    for k, ci in enumerate(idx):
        per_class.append({
            "class": names[int(ci)] if int(ci) < len(names) else str(ci),
            "ap50": round(float(ap50[k]), 4) if k < len(ap50) else None,
            "ap50_95": round(float(ap[k]), 4) if k < len(ap) else None,
        })
    return {
        "map50": round(float(box.map50), 4),
        "map50_95": round(float(box.map), 4),
        "precision": round(float(box.mp), 4),
        "recall": round(float(box.mr), 4),
        "per_class": per_class,
        "speed_ms_per_image": {k: round(float(v), 2) for k, v in dict(metrics.speed).items()},
        "wall_time_s": round(wall_s, 1),
    }


def main(argv: list[str] | None = None) -> int:
    from ultralytics import YOLO

    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--finetuned", required=True)
    ap.add_argument("--zeroshot", default="yolov8s-worldv2.pt")
    ap.add_argument("--split", default="test")
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--batch", type=int, default=32)
    ap.add_argument("--device", default="0")
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    names = _yaml_names(Path(args.data))
    common = dict(data=args.data, split=args.split, imgsz=args.imgsz, batch=args.batch, device=args.device,
                  plots=True, project=str(out / "val_runs"), exist_ok=True)

    results = {"split": args.split, "classes": names, "settings": {k: v for k, v in common.items() if k != "project"}}

    t0 = time.time()
    ft = YOLO(args.finetuned)
    results["finetuned"] = {"weights": Path(args.finetuned).name, **_summarise(ft.val(name="finetuned", **common),
                                                                              names, time.time() - t0)}

    t0 = time.time()
    zs = YOLO(args.zeroshot)
    zs.set_classes(names)  # prompts = the dataset's English class names, same order as data.yaml
    results["zeroshot"] = {"weights": args.zeroshot, "prompts": names,
                           **_summarise(zs.val(name="zeroshot", **common), names, time.time() - t0)}

    (out / "detector_metrics.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"{'model':<12}{'mAP50':>8}{'mAP50-95':>10}{'P':>8}{'R':>8}")
    for key in ("finetuned", "zeroshot"):
        r = results[key]
        print(f"{key:<12}{r['map50']:>8.3f}{r['map50_95']:>10.3f}{r['precision']:>8.3f}{r['recall']:>8.3f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
