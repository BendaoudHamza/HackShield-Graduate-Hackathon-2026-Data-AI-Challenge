"""Usage : python eval/evaluate.py [--llm]   (lance d'abord eval/build_cases.py)"""
import json
import math
import statistics
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from vericlaim import llm
from vericlaim.evidence_store import load_store, validate_citations
from vericlaim.loader import load_claims, load_clauses, load_policies
from vericlaim.orchestrator import build_store, make_context
from vericlaim.pipeline import decide

DATA = ROOT / "eval" / "dataset"
OUT = ROOT / "eval" / "results"


def prf(pairs, positive):
    tp = sum(e == positive and p == positive for e, p in pairs)
    fp = sum(e != positive and p == positive for e, p in pairs)
    fn = sum(e == positive and p != positive for e, p in pairs)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"precision": round(precision, 3), "rappel": round(recall, 3), "f1": round(f1, 3),
            "vp": tp, "fp": fp, "fn": fn, "support": tp + fn}


def classification(pairs):
    labels = sorted({x for pair in pairs for x in pair})
    count = Counter(pairs)
    return {"exactitude": f"{sum(e == p for e, p in pairs)}/{len(pairs)}",
            "confusion (lignes = attendu)": {e: {p: count[e, p] for p in labels} for e in labels},
            "par_classe": {c: prf(pairs, c) for c in labels}}


def main():
    text_llm = llm.text_from_env() if "--llm" in sys.argv else None
    if "--llm" in sys.argv and text_llm is None:
        sys.exit("--llm demande mais GROQ_API_KEY absente")
    if "--llm" not in sys.argv:  # les agents d'extraction lisent aussi la cle
        import os
        os.environ.pop("GROQ_API_KEY", None)
        os.environ.pop("LLM_API_KEY", None)
    expected = {r["claim_id"]: r for r in json.loads((DATA / "expected.json").read_text(encoding="utf-8"))}
    policies, clauses = load_policies(DATA), load_clauses()
    rows, agent_errors, crashes = [], Counter(), []
    with tempfile.TemporaryDirectory() as tmp:
        for claim in load_claims(DATA):
            e = expected[claim.claim_id]
            start = time.perf_counter()
            try:
                built = build_store(make_context(claim, policies, DATA))
                d = decide(built, text_llm, Path(tmp))
                ms = (time.perf_counter() - start) * 1000
                store = load_store(Path(tmp) / claim.claim_id / "evidence_store.json")
                from vericlaim.fraud import risk_level
                try:
                    validate_citations(d.citations, store, clauses)
                    valid = True
                except Exception:
                    valid = False
                got = {"decision": d.decision, "route": d.route, "risk": risk_level(store),
                       "amount": d.eligible_amount_eur, "citations": d.citations, "valid": valid,
                       "signals": d.fraud_signals, "score": d.fraud_score}
                for err in built.errors:
                    agent_errors[err.agent] += 1
            except Exception as exc:
                ms = (time.perf_counter() - start) * 1000
                crashes.append(f"{claim.claim_id}: {type(exc).__name__}: {exc}")
                got = {"decision": "crash", "route": "crash", "risk": "crash", "amount": None,
                       "citations": [], "valid": False, "signals": [], "score": None}
            time.sleep(15 if text_llm else 0); rows.append({"claim_id": claim.claim_id, "note": e["note"], "group": e["group"],
                         "expected": e, "got": got, "ms": ms})

    def report(subset):
        pairs = lambda k_e, k_g: [(r["expected"][k_e], r["got"][k_g]) for r in subset]
        amounts = [r for r in subset if r["expected"]["eligible_amount_eur"] is not None]
        fraud = [("fraude" if r["expected"]["route"] == "fraud_review" else "autre",
                  "fraude" if r["got"]["route"] == "fraud_review" else "autre") for r in subset]
        auto = [r for r in subset if r["got"]["route"] == "automatic"]
        return {
            "n": len(subset),
            "decision": classification(pairs("coverage_decision", "decision")),
            "route": classification(pairs("route", "route")),
            "risque": classification(pairs("fraud_risk", "risk")),
            "detection_fraude (route fraud_review)": prf(fraud, "fraude"),
            "montant_exact": f"{sum(r['got']['amount'] == r['expected']['eligible_amount_eur'] for r in amounts)}/{len(amounts)}",
            "decisions_automatiques_fausses": [r["claim_id"] for r in auto
                                               if r["expected"]["route"] != "automatic"
                                               or r["expected"]["coverage_decision"] != r["got"]["decision"]],
            "taux_revue_humaine_ou_fraude": f"{len(subset) - len(auto)}/{len(subset)}",
            "decisions_sans_citation_inexistante": f"{sum(r['got']['valid'] for r in subset)}/{len(subset)}",
            "decisions_sans_aucune_citation": [r["claim_id"] for r in subset if not r["got"]["citations"]],
            "citations_requises_presentes": f"{sum(set(r['expected']['required_citations']) <= set(r['got']['citations']) for r in subset)}/{len(subset)}",
        }

    times = sorted(r["ms"] for r in rows)
    metrics = {
        "llm": bool(text_llm),
        "tous": report(rows),
        "cas": report([r for r in rows if r["group"] == "cas"]),
        "perturbations": report([r for r in rows if r["group"] == "perturbation"]),
        "latence_ms": {"moyenne": round(statistics.mean(times), 1),
                       "p95": round(times[math.ceil(0.95 * len(times)) - 1], 1)},
        "echecs_par_agent": dict(agent_errors),
        "plantages": crashes,
        "llm_stats": llm.STATS,
        "llm_erreurs": llm.ERRORS,
    }
    errors = [r for r in rows if (r["got"]["decision"], r["got"]["route"], r["got"]["risk"]) !=
              (r["expected"]["coverage_decision"], r["expected"]["route"], r["expected"]["fraud_risk"])
              or r["got"]["amount"] != r["expected"]["eligible_amount_eur"] and r["expected"]["eligible_amount_eur"] is not None]
    OUT.mkdir(exist_ok=True)
    suffix = "_llm" if text_llm else ""
    (OUT / f"metrics{suffix}.json").write_text(json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8")
    (OUT / f"predictions{suffix}.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(metrics, indent=1, ensure_ascii=False))
    for r in errors:
        e, g = r["expected"], r["got"]
        print(f"{r['claim_id']} {r['note']}: attendu {e['coverage_decision']}/{e['route']}/{e['fraud_risk']}/{e['eligible_amount_eur']}"
              f" -> {g['decision']}/{g['route']}/{g['risk']}/{g['amount']} score={g['score']} {g['signals']}")


if __name__ == "__main__":
    main()

