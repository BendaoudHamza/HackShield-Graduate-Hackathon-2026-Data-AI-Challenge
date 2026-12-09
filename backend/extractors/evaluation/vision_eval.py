"""Measure a DamageDetector against labelled images.

Usage (from backend/):
    python -m extractors.evaluation.vision_eval --annotations data/vehide/0Val_via_annos.json \
        --images data/vehide/image --limit 50 --output /tmp/vision-eval.json --allow-provider

`--allow-provider` is required because the Gemini detector sends every image to the
provider and is billed. Detection is scored class-agnostically at IoU >= 0.5 (one-to-one
greedy matching); damage type accuracy is reported on matched pairs whose gold class is
mapped. Image-level damage presence is scored separately.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import time
from collections import Counter
from pathlib import Path

from PIL import Image

from ..damage import DamageDetector, DetectorOutputInvalid, DetectorUnavailable
from .metrics import match, prf
from .vehide import GoldSet, load_via


async def evaluate(detector: DamageDetector, gold: GoldSet, threshold: float = 0.5) -> dict:
    tp = fp = fn = 0
    presence = Counter()
    type_hits = type_total = 0
    failures = Counter()
    per_image = []
    started = time.perf_counter()
    model = None
    for item in gold.images:
        t0 = time.perf_counter()
        try:
            with Image.open(item.path) as im:
                im.load()
                output = await detector.detect(im)
        except DetectorUnavailable:
            failures["model_unavailable"] += 1
            per_image.append({"image": item.path.name, "error": "model_unavailable"})
            continue
        except DetectorOutputInvalid:
            failures["schema_invalid"] += 1
            per_image.append({"image": item.path.name, "error": "schema_invalid"})
            continue
        model = output.model
        boxes = [d.bbox for d in output.detections]
        m = match(boxes, item.boxes, threshold)
        tp, fp, fn = tp + m.true_positives, fp + m.false_positives, fn + m.false_negatives
        for i, j, _ in m.pairs:
            if item.types[j] is not None:
                type_total += 1
                type_hits += output.detections[i].damage_type == item.types[j]
        has_gold, has_pred = bool(item.boxes), bool(boxes)
        presence[("tp" if has_pred else "fn") if has_gold else ("fp" if has_pred else "tn")] += 1
        per_image.append({
            "image": item.path.name,
            "gold": len(item.boxes),
            "predicted": len(boxes),
            "matched": m.true_positives,
            "vehicle_visible": output.vehicle_visible,
            "rejected": output.rejected,
            "seconds": round(time.perf_counter() - t0, 3),
        })
    scored = len(gold.images) - sum(failures.values())
    return {
        "images": len(gold.images),
        "scored_images": scored,
        "failures": dict(failures),
        "model": model,
        "iou_threshold": threshold,
        "boxes": {"true_positives": tp, "false_positives": fp, "false_negatives": fn, **prf(tp, fp, fn)},
        "image_damage_presence": {**dict(presence), **prf(presence["tp"], presence["fp"], presence["fn"])},
        "damage_type_accuracy_on_matches": round(type_hits / type_total, 4) if type_total else None,
        "matched_pairs_with_mapped_class": type_total,
        "unmapped_gold_classes": dict(gold.unmapped),
        "skipped": dict(gold.skipped),
        "seconds_total": round(time.perf_counter() - started, 2),
        "per_image": per_image,
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--annotations", type=Path, required=True)
    p.add_argument("--images", type=Path, required=True)
    p.add_argument("--limit", type=int, default=50)
    p.add_argument("--iou", type=float, default=0.5)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--allow-provider", action="store_true", help="confirm that Gemini calls are billed")
    args = p.parse_args()
    if not args.allow_provider:
        raise SystemExit("Refusing to call Gemini without --allow-provider (each image is billed).")
    from ..damage import GeminiDamageDetector

    gold = load_via(args.annotations, args.images, args.limit)
    report = asyncio.run(evaluate(GeminiDamageDetector(), gold, args.iou))
    report["annotations"] = args.annotations.name
    args.output.write_text(json.dumps(report, indent=2))
    print(json.dumps({k: v for k, v in report.items() if k != "per_image"}, indent=2))


if __name__ == "__main__":
    main()
