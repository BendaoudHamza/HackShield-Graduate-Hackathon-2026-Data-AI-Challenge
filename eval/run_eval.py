"""Run the pipeline on a labelled split and compute the metrics of docs/PLAN.md section 6.3.

    python -m eval.run_eval --claims eval/splits/dev --out results/eval/dev
    python -m eval.run_eval --claims data/synthetic-dataset --labels data/synthetic-dataset/expected-results.json \
        --out results/eval/public4

The split folder holds claims.json, policies.json and (unless --labels is given) labels.json.
The damage detector is off in this runner (RunConfig use_detector=False); the weights are committed (D-23).
Writes <out>/metrics.json, <out>/per_case.csv and the per-case outputs of the pipeline (run_batch).
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from eval.metrics import compute

ROOT = Path(__file__).resolve().parents[1]


def load_results(out_dir: Path, claim_ids: list[str]) -> dict:
    results = {}
    for cid in claim_ids:
        d = out_dir / cid / "decision.json"
        t = out_dir / cid / "trace.json"
        if d.is_file() and t.is_file():
            results[cid] = {"decision": json.loads(d.read_text(encoding="utf-8")),
                            "trace": json.loads(t.read_text(encoding="utf-8"))}
    return results


def write_per_case(path: Path, rows: list[dict]) -> None:
    fields = ["claim_id", "scenario", "perturbation", "expected_decision", "predicted_decision", "expected_route",
              "predicted_route", "fraud_score", "eligible_expected", "eligible_predicted", "citation_valid",
              "citations_ok", "expected_errors", "predicted_errors", "total_ms"]
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for r in rows:
            writer.writerow({**r, "expected_errors": ";".join(r["expected_errors"]),
                             "predicted_errors": ";".join(r["predicted_errors"])})


def summary(m: dict) -> str:
    def pct(x):
        return "n/a" if x is None else f"{x * 100:.1f}%"
    lines = [
        f"cases {m['n_cases']} | answered {m['answered']}",
        f"decision accuracy {pct(m['decision_accuracy'])} | route accuracy {pct(m['route_accuracy'])}",
        f"human review rate {pct(m['human_review_rate'])} | ambiguous routed to review "
        f"{pct(m['ambiguous_routed_to_review'])}",
        f"citation validity {pct(m['citation_validity_rate'])} | required citations found "
        f"{pct(m['required_citation_recall'])}",
        f"eligible amount accuracy {pct(m['eligible_amount_accuracy'])} | error state recall "
        f"{pct(m['error_state_recall'])}",
        f"fraud precision {pct(m['fraud']['precision'])} | recall {pct(m['fraud']['recall'])} | "
        f"F1 {m['fraud']['f1']}",
        f"latency mean {m['latency_ms']['mean']} ms | p95 {m['latency_ms']['p95']} ms | "
        f"cost per claim {m['cost_eur_per_claim']} EUR",
    ]
    if m["wrong_decisions"]:
        lines.append(f"wrong decisions: {len(m['wrong_decisions'])}")
        lines += [f"  {w['claim_id']} [{w['scenario'] or '-'}/{w['perturbation'] or '-'}] "
                  f"expected {w['expected']} got {w['predicted']}" for w in m["wrong_decisions"]]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run the pipeline on a split and compute the metrics.")
    ap.add_argument("--claims", type=Path, required=True, help="split folder (claims.json, policies.json)")
    ap.add_argument("--labels", type=Path, help="labels file (default: <claims>/labels.json)")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)

    from vericlaim.orchestrator import RunConfig, run_batch

    labels_path = args.labels or args.claims / "labels.json"
    labels = json.loads(labels_path.read_text(encoding="utf-8"))
    args.out.mkdir(parents=True, exist_ok=True)
    run_batch(args.claims / "claims.json", args.claims / "policies.json", args.out,
              RunConfig(use_detector=False))
    results = load_results(args.out, [lab["claim_id"] for lab in labels])
    metrics = compute(labels, results)
    metrics["labels_file"] = labels_path.as_posix()
    metrics["split_folder"] = args.claims.as_posix()
    (args.out / "metrics.json").write_text(json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8")
    write_per_case(args.out / "per_case.csv", metrics["cases"])
    print(summary(metrics))
    print(f"\nmetrics written to {args.out / 'metrics.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
