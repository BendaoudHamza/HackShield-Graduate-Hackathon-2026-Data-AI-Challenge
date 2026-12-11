"""Print a markdown summary of a metrics JSON and write it next to it (metrics.json -> metrics.md).

Usage: python -m eval.report results/metrics.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def _pct(v: float | None) -> str:
    return "n/a" if v is None else f"{v * 100:.1f} %"


def render(m: dict) -> str:
    meta, rt, tr, fr, op = m["metadata"], m["routing"], m["traceability"], m["fraud"], m["operations"]
    lat = op["latency_ms"]
    cost = op["estimated_cost_eur_per_claim"]
    rows = [
        ("Decision accuracy", _pct(rt["decision_accuracy"])),
        ("Route accuracy", _pct(rt["route_accuracy"])),
        ("Human/fraud review rate", _pct(rt["human_review_rate"])),
        ("Abstention rate (undetermined)", _pct(rt["abstention_rate"])),
        ("Invalid citation rate (target 0)", _pct(tr["invalid_citation_rate"])),
        ("Required citation recall", _pct(tr["required_citation_recall"])),
        ("Decisions without evidence citation", str(tr["decisions_without_evidence_citation"])),
        ("Fraud risk level accuracy (low / high / unknown)", _pct(fr.get("risk_accuracy"))),
        (f"Fraud precision / recall / F1 @ {fr['threshold']}",
         f"{_pct(fr['precision'])} / {_pct(fr['recall'])} / {_pct(fr['f1'])} (n={fr['n_labelled']})"),
        ("Eligible amount exact match", f"{_pct(m['amounts']['eligible_amount_exact_match'])} (n={m['amounts']['n']})"),
        ("Latency mean / p50 / p95", f"{lat['mean']} / {lat['p50']} / {lat['p95']} ms"),
        ("Failure rate", _pct(op["failure_rate"])),
        ("Estimated cost per claim", "n/a" if cost is None else f"{cost} EUR"),
    ]
    cm = fr["confusion"]
    out = [
        f"## Evaluation: `{meta['split']}` ({meta['n_claims']} claims)",
        "",
        f"Pipeline `{meta['pipeline']}`, {meta['mode']} mode, commit `{(meta['git_commit'] or 'unknown')[:7]}`, "
        f"{meta['timestamp']}.",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        *(f"| {k} | {v} |" for k, v in rows),
        "",
        f"### Fraud confusion matrix (threshold {fr['threshold']})",
        "",
        "| | Predicted fraud | Predicted not fraud |",
        "| --- | ---: | ---: |",
        f"| **Labelled fraud** | {cm['tp']} | {cm['fn']} |",
        f"| **Labelled not fraud** | {cm['fp']} | {cm['tn']} |",
        "",
        "### Fraud errors",
        "",
    ]
    errs = [("False positive", e) for e in fr["false_positives"]] + [("False negative", e) for e in fr["false_negatives"]]
    out += [f"- {kind}: `{e['claim_id']}`, score {e['score']}, signals: {'; '.join(e['signals']) or 'none'}"
            for kind, e in errs] or ["- None."]
    if op.get("cost_note"):
        out += ["", f"Cost: {op['cost_note']}."]
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: python -m eval.report results/metrics.json", file=sys.stderr)
        return 2
    path = Path(args[0])
    md = render(json.loads(path.read_text()))
    print(md)
    path.with_suffix(".md").write_text(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
