"""Fraud sensitivity: how decisions move when the fraud weights and thresholds move (D-21).

Runs the pipeline once, then replays only what the settings change (fraud aggregation -> blind arbiter ->
citation validator) for:
  - each signal weight at -20 % and +20 % (one at a time, others at their frozen value);
  - every (medium, high) threshold pair on a 0.20..0.60 grid (step 0.05, medium < high).
For each setting it records decision flips against the frozen baseline and fraud precision / recall / F1
(positive = route fraud_review), plus route and decision accuracy. Output feeds the evaluation dashboard.

Usage:
  python eval/fraud_sensitivity.py                           # public4: the 4 kit cases
  python eval/fraud_sensitivity.py --split eval/splits/dev --history
Writes results/eval/<split>/fraud_sensitivity.json (or --out).

Tuning is allowed on public4 and dev only; on hidden this is a report, never a tuning loop (docs/PLAN.md §6).
"""

from __future__ import annotations

import argparse
import contextlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from vericlaim.arbiter.arbiter import arbitrate  # noqa: E402
from vericlaim.citations.validator import validate_decision  # noqa: E402
from vericlaim.contract.index import ContractIndex  # noqa: E402
from vericlaim.fraud import aggregator  # noqa: E402
from vericlaim.models import CaseLabel, EvidenceStore  # noqa: E402
from vericlaim.orchestrator import RunConfig, _fallback_decision, run_batch  # noqa: E402

KIT = ROOT / "data" / "synthetic-dataset"
WEIGHT_FACTORS = (0.8, 1.2)
GRID = [round(0.20 + 0.05 * i, 2) for i in range(9)]  # 0.20 .. 0.60
REPLAYED_STAGES = {"fraud_aggregator", "arbiter", "citation_validator"}


def load_split(split: str) -> tuple[Path, Path, list[CaseLabel]]:
    if split == "public4":
        raw = json.loads((KIT / "expected-results.json").read_text(encoding="utf-8"))
        labels = [CaseLabel(**r, is_fraud_scenario=r["route"] == "fraud_review") for r in raw]
        return KIT / "claims.json", KIT / "policies.json", labels
    d = Path(split)
    labels = [CaseLabel(**r) for r in json.loads((d / "labels.json").read_text(encoding="utf-8"))]
    return d / "claims.json", d / "policies.json", labels


@contextlib.contextmanager
def fraud_settings(weights: dict[str, float], thresholds: dict[str, float]):
    """Temporarily replace the aggregator's frozen weights and thresholds (restored on exit)."""
    old_w, old_t = dict(aggregator.WEIGHTS), dict(aggregator.THRESHOLDS)
    aggregator.WEIGHTS.update(weights)
    aggregator.THRESHOLDS.update(thresholds)
    try:
        yield
    finally:
        aggregator.WEIGHTS.clear()
        aggregator.WEIGHTS.update(old_w)
        aggregator.THRESHOLDS.clear()
        aggregator.THRESHOLDS.update(old_t)


def _histories(stores: list[EvidenceStore]) -> list[tuple[dict, list]]:
    """Claim history as run_batch builds it: what was seen in the claims processed before each one."""
    out, hashes, photos = [], {}, []
    for s in stores:
        out.append((dict(hashes), list(photos)))
        atts = s.get("ev-form-attachments")
        sha_of = {a["attachment_id"]: a.get("sha256") for a in (atts.attributes["attachments"] if atts else [])}
        for sha in sha_of.values():
            if sha:
                hashes.setdefault(sha, s.claim_id)
        for img in s.by_source("image"):
            if ph := img.attributes.get("phash"):
                photos.append({"phash": ph, "sha256": sha_of.get(img.attributes.get("attachment_id")),
                               "claim_id": s.claim_id, "ref": img.source_ref.split("#")[0]})
    return out


def replay(store: EvidenceStore, index: ContractIndex, history: tuple[dict, list] | None) -> dict:
    s = store.model_copy(deep=True)
    s.stage_results = [r for r in s.stage_results if r.stage not in REPLAYED_STAGES]
    fa, _ = aggregator.run_fraud(s, *(history or (None, None)))
    s.fraud = fa
    decision = arbitrate(EvidenceStore.model_validate_json(s.model_dump_json()))
    report = validate_decision(decision, s, index)
    if not report.valid:
        decision = _fallback_decision(s, decision, report)
    return {"decision": decision.decision, "route": decision.route, "fraud_score": fa.score,
            "fraud_risk": decision.fraud_risk, "citation_valid": report.valid}


def metrics(outcomes: dict[str, dict], labels: list[CaseLabel]) -> dict:
    tp = fp = fn = tn = 0
    route_ok = decision_ok = 0
    for lab in labels:
        o = outcomes[lab.claim_id]
        pred, truth = o["route"] == "fraud_review", bool(lab.is_fraud_scenario)
        tp += pred and truth
        fp += pred and not truth
        fn += truth and not pred
        tn += not pred and not truth
        route_ok += o["route"] == lab.route
        decision_ok += o["decision"] == lab.coverage_decision
    n = len(labels)
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = 2 * precision * recall / (precision + recall) if precision and recall else 0.0 if tp + fp + fn else None
    return {"n": n, "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": _r(precision), "recall": _r(recall), "f1": _r(f1),
            "route_accuracy": _r(route_ok / n), "decision_accuracy": _r(decision_ok / n),
            "fraud_review_rate": _r(sum(o["route"] == "fraud_review" for o in outcomes.values()) / n),
            "human_review_rate": _r(sum(o["route"] != "automatic" for o in outcomes.values()) / n),
            "invalid_citations": sum(not o["citation_valid"] for o in outcomes.values())}


def _r(x: float | None) -> float | None:
    return None if x is None else round(x, 4)


def settings() -> list[dict]:
    base_w, base_t = dict(aggregator.WEIGHTS), dict(aggregator.THRESHOLDS)
    out = [{"id": "baseline", "kind": "baseline", "param": None, "value": None, "weights": {}, "thresholds": {}}]
    for sig, w in base_w.items():
        for f in WEIGHT_FACTORS:
            out.append({"id": f"weight:{sig}:{round((f - 1) * 100):+d}%",
                        "kind": "weight", "param": sig, "value": round(w * f, 4), "factor": f,
                        "weights": {sig: round(w * f, 4)}, "thresholds": {}})
    for med in GRID:
        for high in GRID:
            if med < high:
                out.append({"id": f"thresholds:{med:.2f}/{high:.2f}", "kind": "thresholds",
                            "param": "medium/high", "value": [med, high], "weights": {},
                            "thresholds": {"medium": med, "high": high},
                            "is_frozen": (med, high) == (base_t["medium"], base_t["high"])})
    return out


def run(split: str, history: bool = False) -> dict:
    claims, policies, labels = load_split(split)
    index = ContractIndex()
    results = run_batch(claims, policies, None, RunConfig(use_detector=False, duplicate_signal=history))
    stores = [r.store for r in results]
    hist = _histories(stores) if history else [None] * len(stores)
    by_id = {lab.claim_id for lab in labels}
    stores_h = [(s, h) for s, h in zip(stores, hist, strict=True) if s.claim_id in by_id]

    rows, baseline = [], None
    for st in settings():
        with fraud_settings(st["weights"], st["thresholds"]):
            outcomes = {s.claim_id: replay(s, index, h) for s, h in stores_h}
        if baseline is None:
            baseline = outcomes
        flips = [{"claim_id": cid, "from": f"{baseline[cid]['decision']}/{baseline[cid]['route']}",
                  "to": f"{o['decision']}/{o['route']}", "fraud_score": o["fraud_score"]}
                 for cid, o in outcomes.items()
                 if (o["decision"], o["route"]) != (baseline[cid]["decision"], baseline[cid]["route"])]
        rows.append({**{k: v for k, v in st.items() if k not in ("weights", "thresholds")},
                     "metrics": metrics(outcomes, labels), "n_flips": len(flips), "flips": flips})

    weight_rows = [r for r in rows if r["kind"] == "weight"]
    return {
        "split": split, "n_cases": len(labels), "claim_history": history,
        "frozen": {"weights": dict(aggregator.WEIGHTS), "thresholds": dict(aggregator.THRESHOLDS)},
        "positive_class": "route == fraud_review; truth = CaseLabel.is_fraud_scenario "
                          "(public4: expected route == fraud_review)",
        "summary": {
            "weight_settings": len(weight_rows),
            "weight_settings_with_flips": sum(r["n_flips"] > 0 for r in weight_rows),
            "max_flips_weight": max((r["n_flips"] for r in weight_rows), default=0),
            "threshold_settings": sum(r["kind"] == "thresholds" for r in rows),
        },
        "baseline_outcomes": baseline,
        "settings": rows,
    }


def main(argv: list[str] | None = None) -> Path:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--split", default="public4", help="public4, or a split directory (docs/PLAN.md §4.1)")
    ap.add_argument("--history", action="store_true", help="enable cross-claim signals (generated splits)")
    ap.add_argument("--out", type=Path, help="output JSON (default results/eval/<split>/fraud_sensitivity.json)")
    args = ap.parse_args(argv)
    report = run(args.split, args.history)
    out = args.out or ROOT / "results" / "eval" / Path(args.split).name / "fraud_sensitivity.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    s = report["summary"]
    print(f"{report['split']}: {report['n_cases']} cases, {s['weight_settings']} weight settings "
          f"({s['weight_settings_with_flips']} with flips, max {s['max_flips_weight']}), "
          f"{s['threshold_settings']} threshold settings -> {out}")
    return out


if __name__ == "__main__":
    main()
