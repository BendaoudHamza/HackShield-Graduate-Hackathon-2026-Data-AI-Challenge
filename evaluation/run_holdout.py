"""Evalue le jeu de test cache data/holdout-dataset (etiquettes figees avant execution).

Usage : python -m evaluation.run_holdout [--no-dense]   -> results/holdout_report.json
"""
from __future__ import annotations

import argparse
import json

from vericlaim.config import DATA_DIR, RESULTS_DIR
from vericlaim.orchestrator import process_claim

HOLDOUT_DIR = DATA_DIR / "holdout-dataset"


def compare(d: dict, exp: dict) -> dict:
    clauses = {c for c in d["citations"] if c.startswith("C-")}
    checks = {"decision": d["decision"] == exp["coverage_decision"]}
    if "route_in" in exp:
        checks["route"] = d["route"] in exp["route_in"]
    else:
        checks["route"] = d["route"] == exp["route"]
    if exp.get("fraud_risk") is not None:
        checks["fraud_risk"] = d["fraud_risk"] == exp["fraud_risk"]
    checks["citations"] = set(exp.get("required_citations", [])) <= clauses
    if "eligible_amount_eur" in exp:
        checks["amount"] = d["eligible_amount_eur"] is not None and abs(d["eligible_amount_eur"] - exp["eligible_amount_eur"]) < 1
    return {"claim_id": exp["claim_id"], "pass": all(checks.values()), "checks": checks,
            "expected": exp, "got": {k: d[k] for k in ("decision", "route", "fraud_risk", "fraud_score",
                                                      "eligible_amount_eur", "citations", "explanation")}}


def run(use_dense: bool = True) -> dict:
    claims = json.loads((HOLDOUT_DIR / "claims.json").read_text(encoding="utf-8"))
    policies = json.loads((HOLDOUT_DIR / "policies.json").read_text(encoding="utf-8"))
    expected = {e["claim_id"]: e for e in json.loads((HOLDOUT_DIR / "expected-results.json").read_text(encoding="utf-8"))}
    rows = []
    for c in claims:
        r = process_claim(c, policies, HOLDOUT_DIR, use_dense=use_dense)
        rows.append(compare(r.decision.model_dump(mode="json"), expected[c["claim_id"]]))
    n = len(rows)
    agg = {k: round(sum(r["checks"][k] for r in rows if k in r["checks"]) /
                    max(1, sum(1 for r in rows if k in r["checks"])), 3)
           for k in ("decision", "route", "fraud_risk", "citations", "amount")}
    exp_auto = {r["claim_id"] for r in rows if r["expected"].get("route") == "automatic"}
    got_auto = {r["claim_id"] for r in rows if r["got"]["route"] == "automatic"}
    return {"jeu": "data/holdout-dataset (12 cas, etiquettes figees avant execution)",
            "cas_conformes": f"{sum(r['pass'] for r in rows)}/{n}",
            "exactitude_par_champ": agg,
            "precision_routage_automatique": round(len(exp_auto & got_auto) / len(got_auto), 3) if got_auto else None,
            "automatique_a_tort": sorted(got_auto - exp_auto),
            "cas": rows}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-dense", action="store_true")
    args = ap.parse_args(argv)
    rep = run(use_dense=not args.no_dense)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (RESULTS_DIR / "holdout_report.json").write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
    for r in rep["cas"]:
        bad = [k for k, v in r["checks"].items() if not v]
        print(f"{r['claim_id']}  {r['got']['decision']:<13} {r['got']['route']:<13} {r['got']['fraud_risk']:<8} "
              f"{'OK' if r['pass'] else 'ECART ' + str(bad)}")
    print(f"\n{rep['cas_conformes']} cas conformes | par champ : {rep['exactitude_par_champ']} | "
          f"automatique a tort : {rep['automatique_a_tort'] or 'aucun'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
