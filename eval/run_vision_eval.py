"""Measure the image agent on the VehiDE sample (data/vision-split/split.json).

Usage: python -m eval.run_vision_eval --set dev|test [--limit N] [--concurrency 4] [--out results/vision-dev.json]
Needs data/vehide/ (see data/vehide/README.md). Uses the image agent's backend: the local trained model if
models/damage-effnet-b0.pt exists, else an LLM if LLM_API_KEY is set, else mock (meaningless numbers).
Tune on --set dev only; run --set test once, for the final numbers.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from eval.run_eval import _git_commit, percentile, usage_cost_eur
from vericlaim.agents import image_agent
from vericlaim.models import AgentError

ROOT = Path(__file__).resolve().parent.parent
SPLIT = ROOT / "data" / "vision-split"
VEHIDE = ROOT / "data" / "vehide"
SIDE = {"left_side", "right_side"}  # a "side" zone label accepts either


async def _one(row: dict, sem: asyncio.Semaphore) -> dict:
    rec = {"image": row["image"], "vehide_class": row["vehide_class"], "accepted_types": row["accepted_types"]}
    path = VEHIDE / row["image"]
    async with sem:
        start = time.perf_counter()
        try:
            by_id = {e.evidence_id: e for e in await image_agent.run({}, {path.name: path})}
            base = f"ev-image-{image_agent._slug(path.stem)}"
            area, dtype, sev = (by_id[f"{base}-{k}"] for k in ("area", "damage-type", "severity"))
            meta = area.attributes["meta"]
            rec.update(error=None, pred_type=dtype.attributes["damage_type"], pred_area=area.attributes["damaged_area"],
                       pred_severity=sev.attributes["severity"], confidence=area.confidence,
                       model=meta["model"], prompt_tokens=meta.get("prompt_tokens", 0),
                       completion_tokens=meta.get("completion_tokens", 0))
        except AgentError as e:
            rec.update(error=e.code, detail=e.detail)
        rec["latency_ms"] = round((time.perf_counter() - start) * 1000, 1)
    return rec


def compute_metrics(records: list[dict], zones: dict[str, str]) -> dict:
    """Failures count as wrong. Zone accuracy only on images a human labelled (not "unclear")."""
    n = len(records)
    ok = [r for r in records if not r["error"]]
    div = lambda a, b: round(a / b, 4) if b else None  # noqa: E731
    correct = lambda r: not r["error"] and r["pred_type"] in r["accepted_types"]  # noqa: E731

    per_class, confusion = {}, {}
    for cls in sorted({r["vehide_class"] for r in records}):
        rows = [r for r in records if r["vehide_class"] == cls]
        per_class[cls] = div(sum(map(correct, rows)), len(rows))
        confusion[cls] = dict(Counter(r["error"] or r["pred_type"] for r in rows))

    zoned = [r for r in ok if zones.get(r["image"]) not in (None, "", "unclear")]
    zone_hit = [r for r in zoned if r["pred_area"] == zones[r["image"]]
                or (zones[r["image"]] == "side" and r["pred_area"] in SIDE)]
    lat = [r["latency_ms"] for r in records]
    usage = [{"model": r["model"], "prompt_tokens": r["prompt_tokens"], "completion_tokens": r["completion_tokens"]}
             for r in ok if r.get("model") and not r["model"].startswith(("mock", "local:"))]  # local = free
    cost = usage_cost_eur(usage) if usage else 0.0
    return {
        "n_images": n,
        "type_accuracy": div(sum(map(correct, records)), n),
        "per_class_accuracy": per_class,
        "confusion": confusion,  # VehiDE class -> predicted type (or error code) counts
        "damage_detection_rate": div(sum(r["pred_type"] not in ("none", "unknown") for r in ok), n),
        "unusable_rate": div(sum(r["error"] == "low_quality" for r in records), n),
        "failures": dict(Counter(r["error"] for r in records if r["error"])),
        "zone": {"n_labelled": len(zoned), "accuracy": div(len(zone_hit), len(zoned)),
                 "predicted_unknown": sum(r["pred_area"] == "unknown" for r in zoned)},
        "latency_ms": {"p50": percentile(lat, 50), "p95": percentile(lat, 95)},
        "tokens": {k: sum(r.get(k, 0) for r in ok) for k in ("prompt_tokens", "completion_tokens")},
        "cost_eur": {"total": cost, "per_image": div(cost, n) if cost is not None else None},
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--set", choices=["dev", "test"], default="dev")
    ap.add_argument("--limit", type=int, help="only the first N images (smoke test)")
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)

    if not (VEHIDE / "0Val_via_annos.json").is_file():
        print("error: VehiDE not found in data/vehide/ (see data/vehide/README.md)", file=sys.stderr)
        return 2
    backend = image_agent._backend()
    if backend == "mock":
        print("warning: mock mode (no trained model, no LLM key, or VERICLAIM_MOCK=1): numbers are meaningless",
              file=sys.stderr)
    if args.set == "test":
        print("note: test set = final numbers only. Do not change the prompt based on these results.", file=sys.stderr)

    rows = [r for r in json.loads((SPLIT / "split.json").read_text()) if r["set"] == args.set][:args.limit]
    with (SPLIT / "zone-labels.csv").open() as f:
        zones = {r["image"]: r["zone"].strip() for r in csv.DictReader(f)}

    async def run_all() -> list[dict]:
        sem = asyncio.Semaphore(args.concurrency)
        return await asyncio.gather(*(_one(r, sem) for r in rows))

    records = asyncio.run(run_all())
    out = args.out or ROOT / "results" / f"vision-{args.set}.json"
    metrics = {"metadata": {"set": args.set, "backend": backend,
                            "model": {"llm": os.getenv("LLM_MODEL"), "local": image_agent.damage_model.WEIGHTS.stem}.get(backend, "mock"),
                            "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                            "git_commit": _git_commit()},
               **compute_metrics(records, zones), "per_image": records}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(metrics, indent=2) + "\n")
    print(json.dumps({k: metrics[k] for k in ("n_images", "type_accuracy", "per_class_accuracy", "zone",
                                              "failures", "latency_ms", "cost_eur")}, indent=2))
    print(f"Wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
