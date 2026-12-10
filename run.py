"""Usage : python run.py            (4 cas + metriques)
          python run.py CLM-SYN-001
          python run.py --image chemin/photo.jpg
"""
import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

from vericlaim import llm
from vericlaim.agents.image_agent import parse_photo
from vericlaim.interfaces import ExtractionError

from vericlaim.fraud import risk_level
from vericlaim.loader import load_claims, load_expected
from vericlaim.evidence_store import load_store
from vericlaim.pipeline import RESULTS_DIR, run_claim


def report_llm() -> None:
    if not llm.api_key():
        print("LLM : desactive (GROQ_API_KEY absente)")
        return
    print(f"LLM : {llm.STATS}")
    for error in llm.ERRORS:
        print("ERREUR LLM :", error)


def main() -> None:
    if len(sys.argv) > 2 and sys.argv[1] == "--image":
        if not Path(sys.argv[2]).is_file():
            print(f"Fichier introuvable : {sys.argv[2]}")
            return
        try:
            print(parse_photo(Path(sys.argv[2]), llm.vision_from_env()).model_dump_json(indent=2))
        except ExtractionError as exc:
            print(f"{exc.state} : {exc}")
        report_llm()
        return
    if len(sys.argv) > 1:
        print(run_claim(sys.argv[1]).model_dump_json(indent=2))
        report_llm()
        return
    expected = load_expected()  # correction : utilisee ici seulement, jamais par le pipeline
    rows, times = [], []
    for claim in load_claims():
        start = time.perf_counter()
        d = run_claim(claim.claim_id)
        times.append((time.perf_counter() - start) * 1000)
        e = expected[claim.claim_id]
        risk = risk_level(load_store(RESULTS_DIR / claim.claim_id / "evidence_store.json"))
        rows.append((d.decision == e.coverage_decision, d.route == e.route, risk == e.fraud_risk,
                     set(e.required_citations) <= set(d.citations)))
        print(f"{claim.claim_id}  {d.decision:13} {d.route:13} risque={risk:8} montant={d.eligible_amount_eur}")
        if claim.claim_id == "CLM-SYN-001":
            (RESULTS_DIR / "example-decision.json").write_text(d.model_dump_json(indent=2), encoding="utf-8")
    metrics = {name: f"{sum(r[i] for r in rows)}/{len(rows)}" for i, name in
               enumerate(["decision", "route", "risque_fraude", "citations_requises"])}
    metrics["latence_moyenne_ms"] = round(statistics.mean(times), 2)
    metrics["latence_max_ms"] = round(max(times), 2)
    print(json.dumps(metrics, indent=2))
    (RESULTS_DIR / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    report_llm()


if __name__ == "__main__":
    main()
