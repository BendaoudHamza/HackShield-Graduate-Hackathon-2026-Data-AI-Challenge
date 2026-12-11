"""Execute les 4 cas CLM-SYN-001..004 et compare a expected-results.json.

Ecrit :
- results/decisions.json          : decision + EvidenceStore + trace de chaque cas
- results/example-decision.json   : la decision du cas 001 (format RESULTS_EXPECTATIONS.md)
- results/letters/<claim_id>.txt  : projets de lettre
- results/synthetic_report.json   : comparaison attendu / obtenu
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from vericlaim.config import RESULTS_DIR, SYNTHETIC_DIR
from vericlaim.orchestrator import process_claim


def load_synthetic() -> tuple[list[dict], list[dict], dict[str, dict]]:
    claims = json.loads((SYNTHETIC_DIR / "claims.json").read_text(encoding="utf-8"))
    policies = json.loads((SYNTHETIC_DIR / "policies.json").read_text(encoding="utf-8"))
    expected = json.loads((SYNTHETIC_DIR / "expected-results.json").read_text(encoding="utf-8"))
    return claims, policies, {e["claim_id"]: e for e in expected}


def compare(decision: dict, exp: dict) -> dict:
    clauses = {c for c in decision["citations"] if c.startswith("C-")}
    checks = {
        "decision": decision["decision"] == exp["coverage_decision"],
        "route": decision["route"] == exp["route"],
        "fraud_risk": decision["fraud_risk"] == exp["fraud_risk"],
        "citations": set(exp["required_citations"]) <= clauses,
    }
    return {"claim_id": exp["claim_id"], "pass": all(checks.values()), "checks": checks,
            "expected": exp, "got": {k: decision[k] for k in ("decision", "route", "fraud_risk", "citations")}}


def run_all(use_dense: bool = True, out_dir: Path = RESULTS_DIR, write: bool = True) -> list[dict]:
    claims, policies, expected = load_synthetic()
    results = [process_claim(c, policies, SYNTHETIC_DIR, use_dense=use_dense) for c in claims]
    report = [compare(r.decision.model_dump(mode="json"), expected[r.claim_id])
              for r in results if r.claim_id in expected]
    if write:
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "letters").mkdir(exist_ok=True)
        (out_dir / "decisions.json").write_text(
            json.dumps([r.to_dict() for r in results], indent=2, ensure_ascii=False), encoding="utf-8")
        (out_dir / "example-decision.json").write_text(
            json.dumps(results[0].decision.model_dump(mode="json"), indent=2, ensure_ascii=False), encoding="utf-8")
        for r in results:
            (out_dir / "letters" / f"{r.claim_id}.txt").write_text(r.letter, encoding="utf-8")
        (out_dir / "synthetic_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False),
                                                       encoding="utf-8")
    return [{"result": r, "report": rep} for r, rep in zip(results, report)]


def print_table(rows: list[dict]) -> None:
    print(f"{'dossier':<12} {'decision':<13} {'route':<13} {'fraude':<16} {'montant':>8}  "
          f"{'citations clauses':<18} {'ms':>6}  attendu")
    for row in rows:
        d, rep = row["result"].decision, row["report"]
        clauses = ",".join(c for c in d.citations if c.startswith("C-"))
        amount = f"{d.eligible_amount_eur:.0f}" if d.eligible_amount_eur is not None else "-"
        print(f"{d.claim_id:<12} {d.decision:<13} {d.route:<13} {d.fraud_risk + f' ({d.fraud_score:.2f})':<16} "
              f"{amount:>8}  {clauses:<18} {row['result'].total_latency_ms:>6.0f}  "
              f"{'OK' if rep['pass'] else 'ECART ' + str([k for k, v in rep['checks'].items() if not v])}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="VeriClaim : execute les 4 cas synthetiques")
    ap.add_argument("--no-dense", action="store_true", help="recherche contrat en BM25 seul (hors ligne)")
    ap.add_argument("--no-write", action="store_true", help="ne pas ecrire dans results/")
    args = ap.parse_args(argv)
    rows = run_all(use_dense=not args.no_dense, write=not args.no_write)
    print_table(rows)
    passed = sum(r["report"]["pass"] for r in rows)
    print(f"\n{passed}/{len(rows)} cas conformes a expected-results.json")
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
