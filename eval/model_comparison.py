"""Compare the YOLO damage-detector runs -> results/vision/model_comparison.json.

- Validation: runs/vehide/<run>/results.csv (per-epoch metrics on the VehiDE validation half,
  written by Ultralytics during training) and args.yaml; the best epoch by mAP50-95.
- Test split (1,162 images, the same split for every model): the shipped model's numbers come from
  results/vision/test_metrics.json (training/eval_yolo.py). The two 896 px runs were evaluated on the
  same split with the Ultralytics validator; their output folders
  (runs/detect/runs/vehide/<run>_test) hold only plots, so the numbers are recorded below.
- CPU latency, measured the same way for all three (LATENCY_PROTOCOL), is recorded below. It is a
  separate measurement from results/vision/latency_cpu.json (the earlier single-model benchmark).

runs/ is gitignored, so the JSON is committed for the web app and the docs.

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
    ("yolo11s_896", "YOLO11s @ 896", False),
    ("yolo11m_896", "YOLO11m @ 896", False),
]
TEST_SPLIT = "VehiDE test half, 1,162 images, the same split for every model (training/vehide_to_yolo.py)"
LATENCY_PROTOCOL = (
    "Ultralytics predict, batch 1, 5 warm-up runs, then 50 test images, device=cpu, Intel Core i5 "
    "(13th gen); the same protocol for the three models. GPU: inference time per image on the "
    "training GPU."
)
# Test-split results of the 896 px runs (Ultralytics validator on the test split, 2026-12-10).
RECORDED_TEST = {
    "yolo11s_896": {
        "source": "runs/detect/runs/vehide/yolo11s_896_test",
        "mAP50": 0.478,
        "mAP50_95": 0.295,
        "precision": 0.588,
        "recall": 0.456,
        "per_class_mAP50": {
            "scratch": 0.309,
            "dent": 0.311,
            "crack": 0.301,
            "missing_part": 0.613,
            "broken_lamp": 0.522,
            "puncture": 0.463,
            "broken_glass": 0.825,
        },
    },
    "yolo11m_896": {
        "source": "runs/detect/runs/vehide/yolo11m_896_test",
        "mAP50": 0.471,
        "mAP50_95": 0.292,
        "precision": 0.574,
        "recall": 0.444,
        "per_class_mAP50": {
            "scratch": 0.331,
            "dent": 0.284,
            "crack": 0.285,
            "missing_part": 0.606,
            "broken_lamp": 0.519,
            "puncture": 0.456,
            "broken_glass": 0.818,
        },
    },
}
RECORDED_LATENCY = {  # LATENCY_PROTOCOL; size of the weights file
    "yolo11s": {"cpu_mean_s": 0.103, "cpu_p95_s": 0.120, "gpu_ms": 4.7, "size_mb": 19.0},
    "yolo11s_896": {"cpu_mean_s": 0.174, "cpu_p95_s": 0.219, "gpu_ms": 8.7, "size_mb": 19.0},
    "yolo11m_896": {"cpu_mean_s": 0.455, "cpu_p95_s": 0.504, "gpu_ms": 19.8, "size_mb": 40.5},
}
DECISION = (
    "Keep YOLO11s @ 640. Same overall accuracy as the 896 px runs, the best box precision "
    "(mAP50-95) and the best results on large damage (missing part, broken glass), which drives the "
    "severity checks; and the fastest on CPU (0.103 s per photo vs 0.174 s and 0.455 s)."
)
FINDING = (
    "896 px input helps thin or small damage (YOLO11s @ 896: crack +2.6, puncture +1.2, scratch +1.1 "
    "mAP50 points; YOLO11m @ 896 is the best on scratches, +3.3) but loses on large damage (missing "
    "part -2.1 to -2.8, broken glass -1.3 to -2.0) and costs more CPU time. The bigger model did not "
    "help overall."
)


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
            m["test"]["per_class_mAP50"] = {c: x["ap50"] for c, x in test["per_class"].items()}
            m["test"]["source"] = "results/vision/test_metrics.json"
        elif m["run"] in RECORDED_TEST:
            m["test"] = dict(RECORDED_TEST[m["run"]])
        if m["run"] in RECORDED_LATENCY:
            m["latency"] = RECORDED_LATENCY[m["run"]]
    if not models:
        print("no training runs found under runs/vehide; nothing written", file=sys.stderr)
        return
    OUT.write_text(
        json.dumps(
            {
                "note": "Compare models on the test split ('test'). 'val' is the best epoch (by mAP50-95) on "
                "the validation half, from each run's training log, and was used only to monitor training.",
                "test_split": TEST_SPLIT,
                "latency_protocol": LATENCY_PROTOCOL,
                "decision": DECISION,
                "finding": FINDING,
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
