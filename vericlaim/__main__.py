"""Ligne de commande.

  python -m vericlaim run data/sample-claim/claim.json
  python -m vericlaim run data/synthetic-dataset/claims.json --claim-id CLM-SYN-003
  python -m vericlaim dataset               # 4 cas synthetiques -> results/
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .orchestrator import DEFAULT_CONTRACT, DEFAULT_POLICIES, ROOT, Pipeline

DATASET = ROOT / "data" / "synthetic-dataset"
RESULTS = ROOT / "results"


def _print(result, verbose: bool) -> None:
    d = result.decision
    print(f"\n=== {d.claim_id} ===")
    print(f"decision={d.decision}  route={d.route}  fraude={d.fraud_score:.2f} ({d.fraud_risk})  "
          f"confiance={d.confidence:.2f}  statut={d.status}  {result.total_ms:.1f} ms")
    if d.eligible_amount_eur is not None:
        print(f"montant eligible : {d.eligible_amount_eur:g} EUR")
    print(f"citations : {', '.join(d.citations)}")
    print(f"explication : {d.explanation}")
    for r in d.reasons:
        print(f"  - {r.text}  [{', '.join(r.citations)}]")
    if d.errors:
        print("etats / erreurs :")
        for e in d.errors:
            print(f"  ! {e.state.value} @{e.step} : {e.message}")
    if verbose and result.evidence_store:
        print("EvidenceStore :")
        for ev in result.evidence_store.evidences:
            print(f"  {ev.evidence_id:<34} {ev.source_type:<8} {ev.confidence:.2f}  {ev.claim}")


def _save(result, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{result.decision.claim_id}.json"
    path.write_text(result.model_dump_json(indent=2), encoding="utf-8")
    return path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="vericlaim")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="traiter un dossier")
    r.add_argument("claim")
    r.add_argument("--claim-id")
    r.add_argument("--policies", default=str(DEFAULT_POLICIES))
    r.add_argument("--contract", default=str(DEFAULT_CONTRACT))
    r.add_argument("--out", default=str(RESULTS))
    r.add_argument("-v", "--verbose", action="store_true")
    ds = sub.add_parser("dataset", help="traiter les 4 cas synthetiques et comparer aux attentes")
    ds.add_argument("--out", default=str(RESULTS / "synthetic"))
    ds.add_argument("-v", "--verbose", action="store_true")
    ev = sub.add_parser("evaluate", help="metriques sur data/eval/<split> (dev ou test)")
    ev.add_argument("--split", choices=["dev", "test", "test-v2", "vehide-dev", "vehide-test"], default="dev")
    sub.add_parser("demo", help="demonstration de soutenance (normal, suspect, incomplet, degrade, validateur)")
    args = ap.parse_args(argv)

    if args.cmd == "demo":
        from .demo import main as demo_main

        return demo_main()

    if args.cmd == "evaluate":
        from .evaluation import evaluate

        m = evaluate(args.split)
        d = m["decision"]
        print(f"[{args.split}] n={m['n_claims']}  decision={d['decision_accuracy']:.3f}  "
              f"route={d['route_accuracy']:.3f}  conjointe={d['joint_accuracy']:.3f}  "
              f"revue humaine={d['human_review_rate_pred']:.3f}  auto-dangereuses={d['unsafe_automatic_count']}  "
              f"fraude F1={m['fraud']['f1']:.3f}  p95={m['operations']['latency_ms_p95']} ms")
        print(f"code sha256 = {m['code_sha256']}")
        print(f"-> results/eval/{args.split}/report.md")
        return 0

    if args.cmd == "run":
        pipe = Pipeline(args.policies, args.contract)
        res = pipe.run_file(args.claim, args.claim_id)
        _print(res, args.verbose)
        print(f"-> {_save(res, Path(args.out))}")
        return 0

    pipe = Pipeline()
    expected = {e["claim_id"]: e for e in json.loads((DATASET / "expected-results.json").read_text("utf-8"))}
    ok_all = True
    rows = []
    for cid in expected:
        res = pipe.run_file(DATASET / "claims.json", cid)
        _print(res, args.verbose)
        _save(res, Path(args.out))
        exp, d = expected[cid], res.decision
        checks = {
            "decision": d.decision == exp["coverage_decision"],
            "route": d.route == exp["route"],
            "fraud_risk": d.fraud_risk == exp["fraud_risk"],
            "citations": set(exp["required_citations"]) <= set(d.citations),
        }
        ok_all &= all(checks.values())
        rows.append((cid, checks))
    print("\n=== Comparaison avec expected-results.json ===")
    for cid, checks in rows:
        print(f"{cid}: " + "  ".join(f"{k}={'OK' if v else 'KO'}" for k, v in checks.items()))
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
