"""Image-level vision metrics and CPU latency for the damage detector (VehiDE test split).

mAP50 (training/eval_yolo.py) is the strict box-level benchmark. The pipeline uses the detector
differently: it asks "is there damage on this photo, and of which kinds?". This script measures
exactly that, per image:
- damage present: any detection >= 0.25 vs any ground-truth box (precision / recall / F1);
- per class: class detected anywhere in the image vs class present in the ground truth.

Predictions are cached in results/vision/test_predictions.json (file names and boxes only, no
pixels), so the metrics can be recomputed without the model. Inference always runs on CPU unless
VERICLAIM_DEVICE says otherwise.

Usage (from the repo root):
    python eval/vision_metrics.py              # predict (or reuse the cache), metrics, latency
    python eval/vision_metrics.py --no-latency
"""

import argparse
import json
import platform
import statistics
import sys
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from vericlaim import vision  # noqa: E402
from vericlaim.config import DAMAGE_MODEL_PATH, RESULTS_DIR  # noqa: E402

TEST_IMAGES = REPO_ROOT / "datasets" / "vehide_yolo" / "images" / "test"
TEST_LABELS = REPO_ROOT / "datasets" / "vehide_yolo" / "labels" / "test"
OUT_DIR = RESULTS_DIR / "vision"
PREDICTIONS = OUT_DIR / "test_predictions.json"
IMAGE_LEVEL = OUT_DIR / "image_level_metrics.json"
LATENCY = OUT_DIR / "latency_cpu.json"
LATENCY_N = 50
WARMUP = 3


def _images() -> list[Path]:
    return sorted(p for p in TEST_IMAGES.iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png"})


def ground_truth() -> dict[str, set[str]]:
    """Image name -> set of ground-truth class names (empty set: no labelled damage)."""
    names = vision.class_names()
    out: dict[str, set[str]] = {}
    for img in _images():
        label = TEST_LABELS / f"{img.stem}.txt"
        lines = label.read_text(encoding="utf-8").split("\n") if label.is_file() else []
        out[img.name] = {names[int(line.split()[0])] for line in lines if line.strip()}
    return out


def predict_all(force: bool = False) -> dict[str, Any]:
    """Run the detector on every test image (or reuse the cache made with the same model)."""
    model_stat = DAMAGE_MODEL_PATH.stat()
    key = {"model": DAMAGE_MODEL_PATH.name, "size": model_stat.st_size, "threshold": vision.CONF_THRESHOLD}
    if PREDICTIONS.is_file() and not force:
        cached = json.loads(PREDICTIONS.read_text(encoding="utf-8"))
        if cached.get("key") == key:
            return cached
    preds: dict[str, list[dict[str, Any]]] = {}
    failed: list[str] = []
    images = _images()
    for i, img in enumerate(images, 1):
        try:
            dets, _, _ = vision.detect(img)
            preds[img.name] = [d.to_dict() for d in dets]
        except Exception:  # VehiDE has a few truly broken JPEGs
            failed.append(img.name)
        if i % 100 == 0:
            print(f"  {i}/{len(images)}", flush=True)
    data = {
        "key": key,
        "device": vision.device(),
        "n_images": len(images),
        "failed": failed,
        "predictions": preds,
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    PREDICTIONS.write_text(json.dumps(data, separators=(",", ":")) + "\n", encoding="utf-8")
    return data


def _prf(tp: int, fp: int, fn: int) -> dict[str, float | int | None]:
    p = tp / (tp + fp) if tp + fp else None
    r = tp / (tp + fn) if tp + fn else None
    f1 = 2 * p * r / (p + r) if p and r else 0.0 if p is not None and r is not None else None
    return {
        "precision": None if p is None else round(p, 4),
        "recall": None if r is None else round(r, 4),
        "f1": None if f1 is None else round(f1, 4),
        "tp": tp,
        "fp": fp,
        "fn": fn,
    }


def image_level(preds: dict[str, list[dict[str, Any]]], gt: dict[str, set[str]]) -> dict[str, Any]:
    """Image-level damage-present and per-class presence metrics from cached predictions."""
    names = [n for n in gt if n in preds]
    tp = fp = fn = tn = 0
    for n in names:
        pos_pred, pos_gt = bool(preds[n]), bool(gt[n])
        tp += pos_pred and pos_gt
        fp += pos_pred and not pos_gt
        fn += pos_gt and not pos_pred
        tn += not pos_gt and not pos_pred
    per_class = {}
    for cls in vision.class_names().values():
        c_tp = sum(cls in gt[n] and any(d["class"] == cls for d in preds[n]) for n in names)
        c_fp = sum(cls not in gt[n] and any(d["class"] == cls for d in preds[n]) for n in names)
        c_fn = sum(cls in gt[n] and not any(d["class"] == cls for d in preds[n]) for n in names)
        per_class[cls] = {**_prf(c_tp, c_fp, c_fn), "images_with_class": c_tp + c_fn}
    return {
        "split": "test",
        "n_images": len(names),
        "images_with_ground_truth_damage": tp + fn,
        "images_without_ground_truth_damage": fp + tn,
        "confidence_threshold": vision.CONF_THRESHOLD,
        "damage_present": {**_prf(tp, fp, fn), "tn": tn},
        "per_class_presence": per_class,
        "note": "Per image: any detection >= threshold vs any ground-truth box; per class: class detected "
        "anywhere vs present in the ground truth. This is how the pipeline uses the detector; mAP50 is the "
        "strict box-level benchmark. Nearly every VehiDE photo shows damage, so 'damage present' precision "
        "says little about false alarms on undamaged cars.",
    }


def latency(n: int = LATENCY_N) -> dict[str, Any]:
    """Warm per-image latency of vision.detect (predict + post-processing), sequential, CPU."""
    import torch

    images = _images()[:n]
    for img in images[:WARMUP]:
        vision.detect(img)
    times = []
    for img in images:
        start = time.perf_counter()
        vision.detect(img)
        times.append((time.perf_counter() - start) * 1000)
    ordered = sorted(times)
    return {
        "device": vision.device(),
        "n_images": len(times),
        "warmup_images": WARMUP,
        "imgsz": vision.model_imgsz(vision.load_model()),
        "mean_ms": round(statistics.fmean(times), 1),
        "p95_ms": round(ordered[max(0, round(0.95 * len(ordered)) - 1)], 1),
        "min_ms": round(ordered[0], 1),
        "max_ms": round(ordered[-1], 1),
        "torch_threads": torch.get_num_threads(),
        "cpu": platform.processor() or platform.machine(),
        "python": platform.python_version(),
        "note": "Includes JPEG decoding and resizing of full-resolution VehiDE photos. Measured while a GPU "
        "training run was using the same machine, so CPU contention may inflate the numbers.",
    }


def main() -> None:
    """Command-line entry point: write image-level metrics and CPU latency to results/vision/."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--force", action="store_true", help="ignore the prediction cache")
    ap.add_argument("--no-latency", action="store_true")
    args = ap.parse_args()
    print(f"device: {vision.device()}")
    data = predict_all(args.force)
    metrics = image_level(data["predictions"], ground_truth())
    IMAGE_LEVEL.write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
    dp = metrics["damage_present"]
    print(
        f"damage present: P {dp['precision']} R {dp['recall']} F1 {dp['f1']} on {metrics['n_images']} images"
    )
    if not args.no_latency:
        lat = latency()
        LATENCY.write_text(json.dumps(lat, indent=2) + "\n", encoding="utf-8")
        print(f"CPU latency: mean {lat['mean_ms']} ms, p95 {lat['p95_ms']} ms")


if __name__ == "__main__":
    main()
