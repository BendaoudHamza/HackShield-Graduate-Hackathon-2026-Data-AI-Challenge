"""CPU latency of the damage detector as the pipeline runs it (load checks passed, fixed settings, thresholds applied).

    python eval/vision/measure_latency.py [--runs 50] [images...]

Without image arguments it cycles over the two images bundled with Ultralytics (bus.jpg, zidane.jpg): they are not
VehiDE images, and this repository stores no raster photos. Writes eval/vision/latency.json.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

from vericlaim.specialists.vision_yolo import load_detector_checked  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("images", nargs="*", type=Path)
    ap.add_argument("--runs", type=int, default=50)
    ap.add_argument("--warmup", type=int, default=2)
    ap.add_argument("--out", type=Path, default=HERE / "latency.json")
    args = ap.parse_args(argv)

    det, why = load_detector_checked()
    if det is None:
        print(f"detector unavailable: {why}")
        return 1
    import torch
    import ultralytics

    images = args.images or [Path(ultralytics.__file__).parent / "assets" / n for n in ("bus.jpg", "zidane.jpg")]
    source = "command-line images" if args.images else "ultralytics bundled images (not VehiDE), cycled"
    for i in range(args.warmup):
        det.detect(images[i % len(images)])

    wall, infer = [], []
    for i in range(args.runs):
        img = images[i % len(images)]
        t0 = time.perf_counter()
        det.detect(img)
        wall.append((time.perf_counter() - t0) * 1000)
        res = det.model.predictor.results[0] if det.model.predictor and det.model.predictor.results else None
        if res is not None:
            infer.append(res.speed["inference"])

    def pct(xs: list[float], q: float) -> float:
        s = sorted(xs)
        return s[min(len(s) - 1, max(0, round(q * len(s)) - 1))]  # nearest-rank

    def summary(xs: list[float]) -> dict:
        return {"mean": round(statistics.fmean(xs), 1), "p50": round(pct(xs, 0.50), 1),
                "p95": round(pct(xs, 0.95), 1), "min": round(min(xs), 1), "max": round(max(xs), 1)}

    report = {
        "what": "detector.detect(): read image, preprocess, YOLO forward, NMS, per-class thresholds (no model load)",
        "device": "cpu", "imgsz": det.imgsz, "runs": args.runs, "warmup_runs": args.warmup,
        "images": [p.name for p in images], "image_source": source,
        "per_image_ms": summary(wall),
        "inference_only_ms": summary(infer) if len(infer) == args.runs else None,
        "machine": {"processor": platform.processor(), "machine": platform.machine(), "os": platform.platform(),
                    "logical_cpus": os.cpu_count(), "torch_threads": torch.get_num_threads()},
        "versions": {"python": platform.python_version(), "torch": torch.__version__,
                     "ultralytics": ultralytics.__version__},
        "weights": det.weights.name, "weights_sha256": det.sha256,
    }
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(report["per_image_ms"]), "->", args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
