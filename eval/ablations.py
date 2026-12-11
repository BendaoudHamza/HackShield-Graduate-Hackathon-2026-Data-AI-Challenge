"""Ablations of docs/PLAN.md section 6.3: what each design choice is worth, measured on the labelled splits.

Variants (each switched off in-process with a patch; no pipeline code is changed):
  - baseline            the frozen pipeline (rules-freeze);
  - no_relevance_gate   the consistency auditor treats every document as related to the declared loss, so an
                        unrelated quote feeds the amount checks and the fraud signals (D-09);
  - fraud_first         the arbiter looks at the fraud score before the cover rules: when the score reaches the
                        high threshold, R1a / R1 / R2 are skipped and R3 (fraud review) decides;
  - no_gate_and_fraud_first  both together (the two choices protect the same cases in depth).
For each variant: decision / route accuracy, fraud precision / recall / F1, citation validity, and the cases whose
decision or route differs from the baseline.

Usage:
  python -m eval.ablations                                    # public4, dev and hidden (if present)
  python -m eval.ablations --splits public4 eval/splits/dev
The hidden split's case files are not committed: regenerate them first (same seed, labels identical):
  python -m eval.generator.generate --split hidden --seed 20261210 --base-draws 12 --pert-draws 6 \
      --variant-draws 8 --out <tmp>/hidden      then pass <tmp>/hidden in --splits
Writes results/eval/ablations.json (or --out). This is a report, never a tuning loop (docs/PLAN.md section 6).
"""

from __future__ import annotations

import argparse
import contextlib
import dataclasses
import json
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path

from eval.metrics import compute
from eval.run_eval import load_results
from vericlaim.arbiter import arbiter
from vericlaim.audit import consistency

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / "data" / "synthetic-dataset"
DEFAULT_SPLITS = ["public4", "eval/splits/dev", "eval/splits/hidden"]  # hidden is skipped if not regenerated
NOT_COVERED = ("outside_period", "excluded", "not_in_coverage")


@contextlib.contextmanager
def no_relevance_gate() -> Iterator[None]:
    original = consistency._relevance_evidence

    def always_relevant(store, prefix, incident_type):
        ev = original(store, prefix, incident_type)
        return ev.model_copy(update={"attributes": {**ev.attributes, "relevant": True,
                                                    "reason": "ablation: relevance gate disabled"}})

    consistency._relevance_evidence = always_relevant
    try:
        yield
    finally:
        consistency._relevance_evidence = original


@contextlib.contextmanager
def fraud_first() -> Iterator[None]:
    original = arbiter.coverage_status

    def coverage_after_fraud(store):
        cov = original(store)
        fa = store.fraud
        if cov.status in NOT_COVERED and fa.score >= fa.thresholds.get("high", 0.5) \
                and arbiter.clause_for(store, "fraud") is not None:
            # hide the cover outcome so that R3 fires first, as an exclusion-last ordering would do
            return dataclasses.replace(cov, status="in_scope")
        return cov

    arbiter.coverage_status = coverage_after_fraud
    try:
        yield
    finally:
        arbiter.coverage_status = original


VARIANTS: dict[str, Callable[[], contextlib.AbstractContextManager]] = {
    "baseline": contextlib.nullcontext,
    "no_relevance_gate": no_relevance_gate,
    "fraud_first": fraud_first,
    "no_gate_and_fraud_first": lambda: _both(no_relevance_gate(), fraud_first()),
}


@contextlib.contextmanager
def _both(a, b) -> Iterator[None]:
    with a, b:
        yield


DESCRIPTIONS = {
    "baseline": "frozen pipeline (rules-freeze)",
    "no_relevance_gate": "every document treated as related to the declared loss (D-09 gate off)",
    "fraud_first": "fraud score checked before the cover rules: R3 pre-empts R1a / R1 / R2 when the score is high",
    "no_gate_and_fraud_first": "both ablations together",
}


def split_paths(split: str) -> tuple[str, Path, Path, Path]:
    if split == "public4":
        return "public4", KIT / "claims.json", KIT / "policies.json", KIT / "expected-results.json"
    d = ROOT / split if not Path(split).is_absolute() else Path(split)
    return d.name, d / "claims.json", d / "policies.json", d / "labels.json"


def run_variant(claims: Path, policies: Path, labels: list[dict], variant: str) -> dict:
    from vericlaim.orchestrator import RunConfig, run_batch

    with tempfile.TemporaryDirectory(prefix=f"vericlaim-abl-{variant}-") as tmp, VARIANTS[variant]():
        run_batch(claims, policies, Path(tmp), RunConfig(use_detector=False))
        return compute(labels, load_results(Path(tmp), [lab["claim_id"] for lab in labels]))


def summarise(m: dict, base: dict | None) -> dict:
    out = {k: m[k] for k in ("n_cases", "decision_accuracy", "route_accuracy", "citation_validity_rate",
                             "eligible_amount_accuracy", "human_review_rate")}
    out["fraud"] = {k: m["fraud"][k] for k in ("precision", "recall", "f1")}
    if base is not None:
        by_id = {c["claim_id"]: c for c in base["cases"]}
        moved = [(by_id[c["claim_id"]]["fraud_score"] or 0.0, c["fraud_score"] or 0.0, c) for c in m["cases"]]
        moved = [(b, a, c) for b, a, c in moved if abs(a - b) > 1e-9]
        out["fraud_score_changed"] = [{"claim_id": c["claim_id"], "scenario": c.get("scenario"),
                                       "baseline": round(b, 3), "ablation": round(a, 3)} for b, a, c in moved]
        out["changed_vs_baseline"] = [
            {"claim_id": c["claim_id"], "scenario": c.get("scenario"), "perturbation": c.get("perturbation"),
             "baseline": f"{by_id[c['claim_id']]['predicted_decision']}/{by_id[c['claim_id']]['predicted_route']}",
             "ablation": f"{c['predicted_decision']}/{c['predicted_route']}",
             "expected": f"{c['expected_decision']}/{c['expected_route']}"}
            for c in m["cases"]
            if (c["predicted_decision"], c["predicted_route"])
            != (by_id[c["claim_id"]]["predicted_decision"], by_id[c["claim_id"]]["predicted_route"])]
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run the PLAN 6.3 ablations on labelled splits.")
    ap.add_argument("--splits", nargs="+", default=DEFAULT_SPLITS)
    ap.add_argument("--out", type=Path, default=ROOT / "results" / "eval" / "ablations.json")
    args = ap.parse_args(argv)

    report: dict = {"variants": DESCRIPTIONS, "splits": {}}
    for split in args.splits:
        name, claims, policies, labels_path = split_paths(split)
        if not claims.is_file() or not labels_path.is_file():
            print(f"skip {split}: claims or labels missing")
            continue
        labels = json.loads(labels_path.read_text(encoding="utf-8"))
        base = run_variant(claims, policies, labels, "baseline")
        report["splits"][name] = {"baseline": summarise(base, None)}
        for variant in [v for v in VARIANTS if v != "baseline"]:
            report["splits"][name][variant] = summarise(run_variant(claims, policies, labels, variant), base)
        for variant, s in report["splits"][name].items():
            print(f"{name:8s} {variant:18s} decision {s['decision_accuracy']:.3f} route {s['route_accuracy']:.3f} "
                  f"fraud P/R {s['fraud']['precision']}/{s['fraud']['recall']} "
                  f"changed {len(s.get('changed_vs_baseline', []))} "
                  f"score moved {len(s.get('fraud_score_changed', []))}")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nwritten to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
