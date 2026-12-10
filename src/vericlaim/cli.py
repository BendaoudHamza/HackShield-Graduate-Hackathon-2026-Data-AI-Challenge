"""CLI: python -m vericlaim.cli  -> processes the 4 synthetic cases and checks expected results."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .letter import draft_letter
from .matrix import render_matrix
from .pipeline import load_inputs, process_claim

ROOT = Path(__file__).resolve().parents[2]


def check(decision, expected) -> dict:
    return {
        "decision": decision.decision == expected["coverage_decision"],
        "route": decision.route == expected["route"],
        "fraud": decision.fraud_level == expected["fraud_risk"],
        "citations": set(expected["required_citations"]) <= set(decision.citations),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="VeriClaim - Team DAIA")
    ap.add_argument("--dataset", default=str(ROOT / "data" / "synthetic-dataset"))
    ap.add_argument("--out", default=str(ROOT / "results"))
    args = ap.parse_args()
    ds, out = Path(args.dataset), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    claims, policies, clauses = load_inputs(ds)
    expected = {e["claim_id"]: e for e in json.loads((ds / "expected-results.json").read_text(encoding="utf-8"))}
    rows, ok_all = [], 0
    from .vision.phash import PhotoRegistry
    registry = PhotoRegistry()
    for raw in claims:
        d, store = process_claim(raw, policies, clauses, ds, registry=registry)
        (out / f"{d.claim_id}.json").write_text(d.model_dump_json(indent=2), encoding="utf-8")
        if store is not None:
            (out / f"{d.claim_id}.evidence-store.json").write_text(store.model_dump_json(indent=2), encoding="utf-8")
            (out / f"{d.claim_id}.matrix.md").write_text(render_matrix(store), encoding="utf-8")
            (out / f"{d.claim_id}.letter.md").write_text(draft_letter(d, store, clauses), encoding="utf-8")
        res = check(d, expected[d.claim_id]) if d.claim_id in expected else {}
        ok = all(res.values()) if res else False
        ok_all += ok
        rows.append((d.claim_id, d.decision, d.route, d.fraud_level, d.fraud_score, "OK" if ok else "KO", d.latency_ms))
    first = out / "CLM-SYN-001.json"
    if first.exists():
        (out / "example-decision.json").write_text(first.read_text(encoding="utf-8"), encoding="utf-8")
    print(f"{'claim':<13}{'decision':<13}{'route':<14}{'fraud':<9}{'score':<7}{'vs attendu':<11}ms")
    for r in rows:
        print(f"{r[0]:<13}{r[1]:<13}{r[2]:<14}{r[3]:<9}{r[4]:<7}{r[5]:<11}{r[6]}")
    print(f"\n{ok_all}/{len(rows)} cas conformes aux resultats attendus -> {out}")
    return 0 if ok_all == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
