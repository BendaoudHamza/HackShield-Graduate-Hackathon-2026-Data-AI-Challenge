"""Run a pipeline on a data split and compute the project's final metrics.

Usage: python -m eval.run_eval --split test-split --pipeline real|fake [--threshold 0.5] [--out results/metrics.json] [--live]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import re
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable

ROOT = Path(__file__).resolve().parent.parent
CONTRACT = ROOT / "data" / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md"
ROUTES = ["automatic", "human_review", "fraud_review"]
STATUSES = ["invalid_input", "low_quality", "extraction_failed", "citation_invalid", "needs_human_review"]

Pipeline = Callable[[dict, dict, Path], Awaitable[Any]]


class PipelineUnavailable(Exception):
    pass


def load_pipeline(name: str) -> Pipeline:
    """Single access point to the pipeline: "real" (vericlaim.orchestrator) or "fake" (eval.fake_pipeline)."""
    if name == "fake":
        from eval.fake_pipeline import process_claim
        return process_claim
    try:
        from vericlaim.orchestrator import process_claim
    except ImportError as e:
        raise PipelineUnavailable(f"cannot import vericlaim.orchestrator.process_claim ({e})") from e
    return process_claim


def _as_dict(obj: Any) -> dict:
    return obj.model_dump() if hasattr(obj, "model_dump") else dict(obj)


def _cost_eur(result: Any) -> float | None:
    """Cost from token usage, if the pipeline exposes result.usage = [{model, prompt_tokens, completion_tokens}]."""
    usage = getattr(result, "usage", None)
    if usage is None:
        return None
    return usage_cost_eur(usage)


def usage_cost_eur(usage: list[dict]) -> float | None:
    """EUR cost of [{model, prompt_tokens, completion_tokens}] via litellm's price table; None if a model is unknown."""
    if not usage:  # no model was called
        return 0.0
    import litellm  # only needed in --live mode
    try:
        usd = sum(sum(litellm.cost_per_token(model=u["model"], prompt_tokens=u["prompt_tokens"],
                                             completion_tokens=u["completion_tokens"])) for u in usage)
    except Exception:  # model missing from litellm's price table
        return None
    return round(usd * 0.92, 6)  # shortcut: fixed USD->EUR rate, update if precise costs matter


async def run_claims(process: Pipeline, claims: list[dict], policies: dict[str, dict], base_dir: Path,
                     live: bool = False) -> list[dict]:
    """Run every claim; an exception is recorded as a failure and never stops the run."""
    records = []
    for claim in claims:
        rec: dict[str, Any] = {"claim_id": claim["claim_id"]}
        start = time.perf_counter()
        try:
            result = await process(claim, policies[claim["policy_id"]], base_dir)
            rec.update(ok=True, decision=_as_dict(result.decision), status=result.status,
                       errors=list(result.errors),
                       evidence_ids=[e["evidence_id"] for e in result.evidence_store.get("evidences", [])],
                       cost_eur=_cost_eur(result) if live else 0.0)
        except Exception as e:
            rec.update(ok=False, status="exception", error=f"{type(e).__name__}: {e}", cost_eur=None)
        rec["latency_ms"] = round((time.perf_counter() - start) * 1000, 2)
        records.append(rec)
    return records


def _div(a: float, b: float) -> float | None:
    return round(a / b, 4) if b else None


def _prf(tp: int, fp: int, fn: int) -> dict:
    p, r = _div(tp, tp + fp), _div(tp, tp + fn)
    f1 = round(2 * p * r / (p + r), 4) if p and r else (0.0 if p is not None and r is not None else None)
    return {"precision": p, "recall": r, "f1": f1}


def percentile(values: list[float], p: float) -> float | None:
    """Nearest-rank percentile."""
    if not values:
        return None
    s = sorted(values)
    return s[max(math.ceil(p / 100 * len(s)) - 1, 0)]


def clause_ids(path: Path = CONTRACT) -> set[str]:
    return set(re.findall(r"Clause (C-\d+)", path.read_text()))


def compute_metrics(records: list[dict], expected: list[dict], threshold: float, clauses: set[str]) -> dict:
    """Failed claims count as wrong for accuracy metrics and are excluded from traceability and fraud metrics."""
    exp = {e["claim_id"]: e for e in expected}
    recs = [r for r in records if r["claim_id"] in exp]
    ok = [r for r in recs if r["ok"]]
    n = len(recs)
    pred_route = {r["claim_id"]: r["decision"]["route"] if r["ok"] else "failed" for r in recs}

    # Decision & routing
    routing: dict[str, Any] = {
        "decision_accuracy": _div(sum(r["ok"] and r["decision"]["decision"] == exp[r["claim_id"]]["coverage_decision"]
                                      for r in recs), n),
        "route_accuracy": _div(sum(pred_route[c] == exp[c]["route"] for c in pred_route), n),
        "human_review_rate": _div(sum(v in ("human_review", "fraud_review") for v in pred_route.values()), n),
        "abstention_rate": _div(sum(r["ok"] and r["decision"]["decision"] == "undetermined" for r in recs), n),
        "per_route": {}, "route_confusion": {},
    }
    for route in ROUTES:
        tp = sum(pred_route[c] == route == exp[c]["route"] for c in pred_route)
        routing["per_route"][route] = {"precision": _div(tp, sum(v == route for v in pred_route.values())),
                                       "recall": _div(tp, sum(exp[c]["route"] == route for c in pred_route))}
        routing["route_confusion"][route] = {p: sum(exp[c]["route"] == route and pred_route[c] == p
                                                    for c in pred_route) for p in [*ROUTES, "failed"]}

    # Traceability
    invalid, no_ev, req, req_hit = [], [], 0, 0
    for r in ok:
        cites = r["decision"]["citations"]
        bad = [c for c in cites if c not in r["evidence_ids"] and c not in clauses]
        if bad:
            invalid.append({"claim_id": r["claim_id"], "invalid": bad})
        if not any(c.startswith("ev-") for c in cites):
            no_ev.append(r["claim_id"])
        required = exp[r["claim_id"]]["required_citations"]
        req, req_hit = req + len(required), req_hit + sum(c in cites for c in required)
    traceability = {"invalid_citation_rate": _div(len(invalid), len(ok)), "invalid_citations": invalid,
                    "required_citation_recall": _div(req_hit, req),
                    "decisions_without_evidence_citation": len(no_ev), "claims_without_evidence_citation": no_ev}

    # A missing score is an abstention. Keep it out of numeric threshold comparisons.
    targets = [r for r in ok if exp[r["claim_id"]].get("fraud_label") is not None]
    labelled = [(r, exp[r["claim_id"]]["fraud_label"]) for r in targets
                if r["decision"]["fraud_score"] is not None]
    risk_cases = [r for r in recs if "fraud_risk" in exp[r["claim_id"]]]
    risk_hits = sum(r["ok"] and r["decision"].get("fraud_risk") == exp[r["claim_id"]]["fraud_risk"]
                    for r in risk_cases)

    def at(t: float) -> dict:
        tp = sum(r["decision"]["fraud_score"] >= t and y for r, y in labelled)
        fp = sum(r["decision"]["fraud_score"] >= t and not y for r, y in labelled)
        fn = sum(r["decision"]["fraud_score"] < t and y for r, y in labelled)
        return {"tp": tp, "fp": fp, "fn": fn, "tn": len(labelled) - tp - fp - fn}

    def scores(label: bool) -> dict:
        s = [r["decision"]["fraud_score"] for r, y in labelled if y == label]
        return {"min": min(s), "mean": round(sum(s) / len(s), 4), "max": max(s)} if s else None

    def errors(fraud: bool) -> list[dict]:  # fraud=False -> false positives, True -> false negatives
        return [{"claim_id": r["claim_id"], "score": r["decision"]["fraud_score"],
                 "signals": r["decision"]["fraud_signals"]}
                for r, y in labelled if y == fraud and (r["decision"]["fraud_score"] >= threshold) != fraud]

    cm = at(threshold)
    fraud = {"n_labelled": len(labelled), "threshold": threshold, **_prf(cm["tp"], cm["fp"], cm["fn"]),
             "risk_accuracy": _div(risk_hits, len(risk_cases)), "n_unscored_labelled": len(targets) - len(labelled),
             "confusion": cm, "score_distribution": {"fraud": scores(True), "not_fraud": scores(False)},
             "false_positives": errors(False), "false_negatives": errors(True),
             "threshold_sweep": [{"threshold": t, **_prf(**{k: v for k, v in at(t).items() if k != "tn"})}
                                 for t in (round(i / 10, 1) for i in range(1, 10))]}

    # Amounts
    amount_cases = [c for c in exp if exp[c].get("expected_eligible_amount_eur") is not None]
    by_id = {r["claim_id"]: r for r in recs}
    hits = sum(c in by_id and by_id[c]["ok"] and by_id[c]["decision"]["eligible_amount_eur"] is not None
               and abs(by_id[c]["decision"]["eligible_amount_eur"] - exp[c]["expected_eligible_amount_eur"]) < 0.01
               for c in amount_cases)

    # Operations
    lat = [r["latency_ms"] for r in recs]
    costs = [r["cost_eur"] for r in recs]
    statuses = Counter(r["status"] for r in recs)
    operations = {
        "latency_ms": {"mean": round(sum(lat) / len(lat), 2) if lat else None,
                       "p50": percentile(lat, 50), "p95": percentile(lat, 95)},
        "failure_rate": _div(sum(not r["ok"] for r in recs), n),
        "failures": [{"claim_id": r["claim_id"], "error": r["error"]} for r in recs if not r["ok"]],
        "status_counts": {s: statuses.get(s, 0) for s in [*STATUSES, "exception"]} | dict(statuses),
        "estimated_cost_eur_per_claim": None if None in costs or not costs else round(sum(costs) / len(costs), 6),
    }
    if None in costs:
        operations["cost_note"] = "pipeline does not expose token usage (result.usage) for every claim"

    return {"n_claims": n, "routing": routing, "traceability": traceability, "fraud": fraud,
            "amounts": {"n": len(amount_cases), "eligible_amount_exact_match": _div(hits, len(amount_cases))},
            "operations": operations}


def _git_commit() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def configure_mode(live: bool) -> str:
    """Image backend for an eval run: paid LLM only with --live, else the free local model, else mock."""
    from vericlaim.agents.damage_model import WEIGHTS
    if live:
        return "live"
    if WEIGHTS.is_file():
        os.environ["VERICLAIM_VISION"] = "local"
        return "local"
    os.environ["VERICLAIM_MOCK"] = "1"
    return "mock"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--split", choices=["test-split", "synthetic-dataset"], default="test-split")
    ap.add_argument("--pipeline", choices=["real", "fake"], default="real")
    ap.add_argument("--threshold", type=float, default=0.5)
    ap.add_argument("--out", type=Path, default=ROOT / "results" / "metrics.json")
    ap.add_argument("--live", action="store_true",
                    help="allow paid LLM calls; default: local image model if trained, else mock")
    args = ap.parse_args(argv)

    mode = configure_mode(args.live)
    try:
        process = load_pipeline(args.pipeline)
    except PipelineUnavailable as e:
        print(f"error: real pipeline not available: {e}. Use --pipeline fake to test the metrics code.",
              file=sys.stderr)
        return 2

    base = ROOT / "data" / args.split
    claims = json.loads((base / "claims.json").read_text())
    policies = {p["policy_id"]: p for p in json.loads((base / "policies.json").read_text())}
    expected = json.loads((base / "expected-results.json").read_text())

    records = asyncio.run(run_claims(process, claims, policies, base, args.live))
    metrics = {"metadata": {"split": args.split, "pipeline": args.pipeline, "mode": mode,
                            "threshold": args.threshold, "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                            "git_commit": _git_commit(), "n_claims": len(claims)},
               **compute_metrics(records, expected, args.threshold, clause_ids())}

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(metrics, indent=2) + "\n")
    per_claim = args.out.parent / f"per-claim-{args.split}.json"
    per_claim.write_text(json.dumps(records, indent=2) + "\n")
    print(f"Wrote {args.out} and {per_claim}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
