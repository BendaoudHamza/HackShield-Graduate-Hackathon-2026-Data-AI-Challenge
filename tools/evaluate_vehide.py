"""Evaluate box localization on VehiDE images withheld from training."""
import argparse
import json
from pathlib import Path
from time import perf_counter

from PIL import Image
from vericlaim.damage import detect_damage


def iou(a, b):
    overlap = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))
    area_a = (a[2] - a[0]) * (a[3] - a[1])
    area_b = (b[2] - b[0]) * (b[3] - b[1])
    return overlap / (area_a + area_b - overlap) if overlap else 0.


def evaluate(rows, model):
    started = perf_counter()
    output = []
    for row in rows:
        with Image.open(row["path"]) as image:
            predictions = detect_damage(image, model)
        output.append((row["boxes"], sorted(predictions, key=lambda p: p["score"], reverse=True)))
    summary = match(output)
    summary["seconds"] = round(perf_counter() - started, 3)
    return summary


def match(output):
    """Greedy one-to-one matching of score-sorted predictions to annotated boxes, at IoU 0.3 and 0.5."""
    summary = {"validation_images": len(output),
               "annotated_boxes": sum(len(a) for a, _ in output),
               "predicted_boxes": sum(len(b) for _, b in output)}
    for threshold in (0.3, 0.5):
        matched = 0
        for truth, predictions in output:
            remaining = list(truth)
            for prediction in predictions:
                if not remaining:
                    break
                overlaps = [iou(prediction["bbox"], box) for box in remaining]
                best = max(overlaps)
                if best >= threshold:
                    remaining.pop(overlaps.index(best))
                    matched += 1
        summary[f"IoU_{threshold}"] = {
            "matched": matched,
            "precision": round(matched / max(1, summary["predicted_boxes"]), 4),
            "recall": round(matched / max(1, summary["annotated_boxes"]), 4),
        }
    return summary

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("model", type=Path)
    args = parser.parse_args()
    print(json.dumps(evaluate(json.loads(args.manifest.read_text()), args.model), indent=2))
