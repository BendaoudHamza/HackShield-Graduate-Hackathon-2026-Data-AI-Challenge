"""Measure the optional LLM explanation writer on the 4 dev cases + 20 hidden-v2 claims (CPU).

Needs a running Ollama with the writer's model; writes results/llm_writer_metrics.json, which
`python -m vericlaim evaluate` renders in results/metrics.md (evaluate itself never calls the LLM).

    python -m eval.llm_writer_eval            # CPU only (VERICLAIM_LLM_NUM_GPU unset = 0)
"""

import json
import random
import re
import statistics
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from eval.perturb import EVAL_PROCESSING_DATE  # noqa: E402
from vericlaim.config import RESULTS_DIR, SYNTHETIC_CLAIMS, SYNTHETIC_EXPECTED  # noqa: E402
from vericlaim.orchestrator import run_claim  # noqa: E402
from vericlaim.writer import model_name, num_gpu  # noqa: E402

HIDDEN_V2 = REPO_ROOT / "data" / "hidden-eval-v2"
N_HIDDEN = 20
SEED = 2026
OUT = RESULTS_DIR / "llm_writer_metrics.json"
REASON_KINDS = [
    ("invented_id", "cites IDs that are not"),
    ("missing_required_clause", "required clause"),
    ("number_not_in_input", "numbers that are not in the input"),
    ("date_not_in_input", "dates that are not in the input"),
    ("forbidden_wording", "forbidden wording"),
    ("letter_not_draft", "not marked as a DRAFT"),
    ("invalid_json", "not valid JSON"),
    ("missing_field", "missing or empty"),
]


def reason_kind(reason: str) -> str:
    """Category of one validator rejection reason."""
    return next((kind for kind, marker in REASON_KINDS if marker in reason), "other")


def _items() -> list[tuple[str, Path, str]]:
    dev = [
        ("dev", SYNTHETIC_CLAIMS, e["claim_id"]) for e in json.loads(SYNTHETIC_EXPECTED.read_text("utf-8"))
    ]
    ids = sorted(e["claim_id"] for e in json.loads((HIDDEN_V2 / "expected.json").read_text("utf-8")))
    hidden = [
        ("hidden_v2", HIDDEN_V2 / "claims.json", c) for c in sorted(random.Random(SEED).sample(ids, N_HIDDEN))
    ]
    return dev + hidden


def _p95(values: list[float]) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(0.95 * (len(ordered) - 1)))] if ordered else 0.0


def _processor() -> str:
    try:
        out = subprocess.run(["ollama", "ps"], capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        return f"unknown ({exc})"
    m = re.search(r"(\d+% (?:CPU|GPU)(?:/\d+% (?:CPU|GPU))?)", out)
    return m.group(1) if m else out.strip()[:200]


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate per-claim writer traces."""
    n = len(rows)
    used = [r for r in rows if r["attempts"]]
    reasons = Counter(reason_kind(x) for r in rows for attempt in r["reasons"] for x in attempt)
    latencies = [r["latency_ms"] for r in rows]
    return {
        "n": n,
        "accepted_first_try": sum(r["outcome"] == "accepted" and r["regenerations"] == 0 for r in rows) / n,
        "accepted": sum(r["outcome"] == "accepted" for r in rows) / n,
        "regenerated": sum(r["regenerations"] > 0 for r in rows) / n,
        "accepted_after_regeneration": sum(
            r["outcome"] == "accepted" and r["regenerations"] > 0 for r in rows
        )
        / n,
        "fallback": sum(r["outcome"] == "fallback" for r in rows) / n,
        "backend_failures": sum(r["outcome"] == "fallback" and not r["attempts_ok"] for r in rows),
        "mean_attempts": statistics.mean(r["attempts"] for r in used) if used else 0.0,
        "rejection_reasons": dict(reasons.most_common()),
        "latency_ms": {"mean": round(statistics.mean(latencies), 1), "p95": round(_p95(latencies), 1)},
        "latency_per_attempt_ms": round(sum(latencies) / max(1, sum(r["attempts"] for r in rows)), 1),
    }


def main() -> None:
    """Run the writer on every item and write results/llm_writer_metrics.json."""
    rows = []
    for set_name, path, cid in _items():
        res = run_claim(path, claim_id=cid, out_root=None, processing_date=EVAL_PROCESSING_DATE, llm=True)
        w = res.trace["writer"]
        row = {
            "set": set_name,
            "claim_id": cid,
            "rule_fired": res.decision.rule_fired,
            "language": w["language"],
            "outcome": w["outcome"],
            "attempts": w["attempts"],
            "regenerations": w["regenerations"],
            "reasons": w["reasons"],
            "reason": w["reason"],
            "latency_ms": w["latency_ms"],
            "attempts_ok": len(w["reasons"]),  # attempts that returned an answer
        }
        rows.append(row)
        print(
            f"{cid:14s} {row['outcome']:9s} attempts={row['attempts']} {row['latency_ms'] / 1000:6.1f} s "
            f"{[reason_kind(x) for a in row['reasons'] for x in a]}",
            flush=True,
        )
    metrics = {
        "model": model_name(),
        "num_gpu": num_gpu(),
        "processor": _processor(),
        "processing_date": EVAL_PROCESSING_DATE.isoformat(),
        "sets": {"dev": 4, "hidden_v2": N_HIDDEN, "hidden_v2_seed": SEED},
        "overall": summarize(rows),
        "claims": rows,
    }
    OUT.write_text(json.dumps(metrics, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(metrics["overall"], indent=2))
    print(f"processor: {metrics['processor']}; wrote {OUT}")


if __name__ == "__main__":
    main()
