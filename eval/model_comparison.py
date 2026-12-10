"""Compare the YOLO damage-detector runs from their training logs -> results/vision/model_comparison.json.

Reads runs/vehide/<run>/results.csv (per-epoch metrics on the VehiDE validation half, written by
Ultralytics during training) and args.yaml. runs/ is gitignored, so the JSON is committed for the
web app. Validation metrics come from training; the test-split numbers are only available for the
shipped model (results/vision/test_metrics.json).

    python -m eval.model_comparison
"""

import csv
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
RUNS = REPO_ROOT / "runs" / "vehide"
OUT = REPO_ROOT / "results" / "vision" / "model_comparison.json"
TEST_METRICS = REPO_ROOT / "results" / "vision" / "test_metrics.json"
CANDIDATES = [
    ("yolo11s", "YOLO11s @ 640", True),
    ("yolo11m_896", "YOLO11m @ 896", False),
    ("yolo11s_896", "YOLO11s @ 896", False),
]


def _args(run: Path) -> dict[str, str]:
    out = {}
    for line in (run / "args.yaml").read_text(encoding="utf-8").splitlines():
        if ":" in line and not line.startswith(" "):
            key, _, value = line.partition(":")
            out[key.strip()] = value.strip()
    return out


def summarize(run: Path, label: str, shipped: bool) -> dict[str, Any] | None:
    """Best validation epoch (by mAP50-95) of one run; None if the run has no results yet."""
    csv_path = run / "results.csv"
    if not csv_path.is_file():
        return None
    with csv_path.open(encoding="utf-8") as fh:
        rows = [{k.strip(): v.strip() for k, v in r.items()} for r in csv.DictReader(fh)]
    if not rows:
        return None
    args = _args(run)
    best = max(rows, key=lambda r: float(r["metrics/mAP50-95(B)"]))
    planned = int(args.get("epochs", "0") or 0)
    done = int(float(rows[-1]["epoch"]))
    return {
        "run": run.name,
        "label": label,
        "model": args.get("model", "").removesuffix(".pt"),
        "imgsz": int(args.get("imgsz", "0") or 0),
        "epochs_done": done,
        "epochs_planned": planned,
        "status": "complete" if planned and done >= planned else "in progress",
        "shipped": shipped,
        "best_epoch": int(float(best["epoch"])),
        "val": {
            "mAP50": round(float(best["metrics/mAP50(B)"]), 4),
            "mAP50_95": round(float(best["metrics/mAP50-95(B)"]), 4),
            "precision": round(float(best["metrics/precision(B)"]), 4),
            "recall": round(float(best["metrics/recall(B)"]), 4),
        },
    }


def main() -> None:
    """Write the comparison JSON from whichever runs exist."""
    models = [s for name, label, shipped in CANDIDATES if (s := summarize(RUNS / name, label, shipped))]
    test = json.loads(TEST_METRICS.read_text(encoding="utf-8")) if TEST_METRICS.is_file() else None
    for m in models:
        if m["shipped"] and test:
            m["test"] = {k: test[k] for k in ("mAP50", "mAP50_95", "precision", "recall")}
    if not models:
        print("no training runs found under runs/vehide; nothing written", file=sys.stderr)
        return
    OUT.write_text(
        json.dumps(
            {
                "note": "Validation metrics are the best epoch (by mAP50-95) on the VehiDE validation half, "
                "from each run's training log; only the shipped model has test-split metrics.",
                "models": models,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    for m in models:
        epochs = f"{m['epochs_done']}/{m['epochs_planned']}"
        print(f"{m['label']:15s} {m['status']:11s} epoch {epochs}  val {m['val']}")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
