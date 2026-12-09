"""VeriClaim Evaluation & Metrics Benchmark (RESULTS_EXPECTATIONS.md).

Measures:
- Decision & routing accuracy on the 4 synthetic cases
- Citation validity rate (must be 100%, 0% hallucinated citations)
- Fraud detection metrics (confusion matrix, precision, recall, F1)
- Robustness perturbations (missing file, hallucinated citation, invalid input)
- Operational metrics (mean/p95 latency, estimated Gemini API cost per claim)

Outputs:
- results/evaluation-metrics.json
- results/evaluation-report.md
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from vericlaim.arbiter import validate_citations
from vericlaim.config import Settings, get_settings
from vericlaim.orchestrator import process_claim
from vericlaim.schemas import EvidenceItem, EvidenceStore


# Approximate Gemini 2.5 Flash pricing (USD per 1M tokens)
GEMINI_INPUT_PRICE_PER_1M = 0.30
GEMINI_OUTPUT_PRICE_PER_1M = 2.50


def _p95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = max(0, math.ceil(0.95 * len(ordered)) - 1)
    return round(ordered[idx], 2)


def _estimate_cost_usd(mode: str, store_chars: int, output_chars: int) -> float:
    if mode != "gemini":
        return 0.0
    in_tokens = max(1, (store_chars + 1200) // 4)
    out_tokens = max(1, output_chars // 4)
    cost = (in_tokens / 1_000_000) * GEMINI_INPUT_PRICE_PER_1M + (
        out_tokens / 1_000_000
    ) * GEMINI_OUTPUT_PRICE_PER_1M
    return round(cost, 6)


def run_evaluation(offline: bool = False) -> dict:
    settings = (
        Settings(gemini_api_key="", gemini_model="gemini-2.5-flash", project_root=ROOT)
        if offline
        else get_settings()
    )
    syn_dir = ROOT / "data" / "synthetic-dataset"
    contract_path = syn_dir / "contracts" / "auto-policy-synthetic.md"
    claims = json.loads((syn_dir / "claims.json").read_text(encoding="utf-8"))
    policies = {p["policy_id"]: p for p in json.loads((syn_dir / "policies.json").read_text(encoding="utf-8"))}
    expected = {e["claim_id"]: e for e in json.loads((syn_dir / "expected-results.json").read_text(encoding="utf-8"))}

    per_case = []
    latencies: list[float] = []
    costs: list[float] = []

    decision_correct = 0
    route_correct = 0
    risk_correct = 0
    required_clauses_hit = 0
    required_clauses_total = 0
    total_citations = 0
    valid_citations = 0
    human_review_count = 0

    # Fraud binary metrics (positive = fraud_risk == "high")
    tp = fp = tn = fn = 0

    for claim in claims:
        cid = claim["claim_id"]
        exp = expected[cid]
        decision, store = process_claim(
            claim_data=claim,
            policy_data=policies[claim["policy_id"]],
            base_dir=syn_dir,
            contract_md_path=contract_path,
            settings=settings,
            source_name="synthetic-dataset/claims.json",
        )

        latencies.append(decision.latency_ms)
        est_cost = _estimate_cost_usd(
            decision.mode,
            len(store.model_dump_json()),
            len(decision.model_dump_json()),
        )
        costs.append(est_cost)

        dec_ok = decision.decision == exp["coverage_decision"]
        rt_ok = decision.route == exp["route"]
        rk_ok = decision.fraud_risk == exp["fraud_risk"]

        decision_correct += int(dec_ok)
        route_correct += int(rt_ok)
        risk_correct += int(rk_ok)
        if decision.needs_human_review:
            human_review_count += 1

        req_cits = exp["required_citations"]
        required_clauses_total += len(req_cits)
        matched_req = [c for c in req_cits if c in decision.citations]
        required_clauses_hit += len(matched_req)

        ok_cits, invalid_cits = validate_citations(decision.citations, store)
        total_citations += len(decision.citations)
        valid_citations += len(decision.citations) - len(invalid_cits)

        actual_fraud_pos = exp["fraud_risk"] == "high"
        pred_fraud_pos = decision.fraud_risk == "high"
        if actual_fraud_pos and pred_fraud_pos:
            tp += 1
        elif not actual_fraud_pos and pred_fraud_pos:
            fp += 1
        elif not actual_fraud_pos and not pred_fraud_pos:
            tn += 1
        else:
            fn += 1

        per_case.append(
            {
                "claim_id": cid,
                "expected_decision": exp["coverage_decision"],
                "actual_decision": decision.decision,
                "decision_ok": dec_ok,
                "expected_route": exp["route"],
                "actual_route": decision.route,
                "route_ok": rt_ok,
                "expected_fraud_risk": exp["fraud_risk"],
                "actual_fraud_risk": decision.fraud_risk,
                "fraud_score": decision.fraud_score,
                "required_citations": req_cits,
                "actual_citations": decision.citations,
                "all_citations_valid": ok_cits,
                "latency_ms": decision.latency_ms,
                "estimated_cost_usd": est_cost,
                "mode": decision.mode,
            }
        )

    # Perturbation / robustness checks
    broken_claim = dict(claims[0])
    broken_claim["claim_id"] = "CLM-PERTURB-MISSING"
    broken_claim["attachments"] = ["../sample-claim/does-not-exist.txt"]
    missing_dec, _ = process_claim(
        claim_data=broken_claim,
        policy_data=policies[broken_claim["policy_id"]],
        base_dir=syn_dir,
        contract_md_path=contract_path,
        settings=Settings(gemini_api_key="", gemini_model="gemini-2.5-flash", project_root=ROOT),
    )

    dummy_store = EvidenceStore(
        claim_id="CLM-HALLUCINATION",
        evidences=[
            EvidenceItem(
                evidence_id="ev-form-incident-date",
                source_type="form",
                claim="Date 2026-11-17",
                confidence=1.0,
            )
        ],
    )
    cit_ok_halluc, invalid_halluc = validate_citations(["ev-form-incident-date", "ev-fake-999"], dummy_store)

    invalid_dec, _ = process_claim(
        claim_data={"claim_id": ""},
        policy_data={},
        base_dir=syn_dir,
        contract_md_path=contract_path,
        settings=Settings(gemini_api_key="", gemini_model="gemini-2.5-flash", project_root=ROOT),
    )

    n = len(claims)
    precision = tp / (tp + fp) if (tp + fp) else 1.0
    recall = tp / (tp + fn) if (tp + fn) else 1.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0

    metrics = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "mode": "gemini" if settings.has_gemini_key else "fallback_deterministic",
        "model": settings.gemini_model if settings.has_gemini_key else "deterministic-local",
        "dataset_size": n,
        "decision_and_routing": {
            "decision_accuracy": round(decision_correct / n, 4),
            "routing_accuracy": round(route_correct / n, 4),
            "fraud_risk_accuracy": round(risk_correct / n, 4),
            "human_review_rate": round(human_review_count / n, 4),
            "invalid_citation_rate": round(1.0 - (valid_citations / total_citations), 4) if total_citations else 1.0,
            "citation_existence_rate": round(valid_citations / total_citations, 4) if total_citations else 0.0,
            "required_clause_recall": round(required_clauses_hit / required_clauses_total, 4)
            if required_clauses_total
            else 0.0,
        },
        "fraud_detection": {
            "threshold_high_risk": 0.60,
            "confusion_matrix": {"tp": tp, "fp": fp, "tn": tn, "fn": fn},
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
        },
        "operational": {
            "mean_latency_ms": round(statistics.mean(latencies), 2) if latencies else 0.0,
            "p95_latency_ms": _p95(latencies),
            "mean_estimated_cost_usd": round(statistics.mean(costs), 6) if costs else 0.0,
            "total_estimated_cost_usd": round(sum(costs), 6),
        },
        "robustness_perturbations": {
            "missing_file_routes_to_human": missing_dec.needs_human_review and missing_dec.route == "human_review",
            "hallucinated_citation_rejected": (not cit_ok_halluc) and ("ev-fake-999" in invalid_halluc),
            "invalid_input_handled": invalid_dec.error_state == "invalid_input" and invalid_dec.needs_human_review,
        },
        "cases": per_case,
    }
    return metrics


def _render_markdown_report(metrics: dict) -> str:
    dr = metrics["decision_and_routing"]
    fd = metrics["fraud_detection"]
    op = metrics["operational"]
    rb = metrics["robustness_perturbations"]
    cm = fd["confusion_matrix"]

    lines = [
        "# VeriClaim - Rapport d'Evaluation",
        "",
        f"- **Date (UTC)** : `{metrics['generated_at_utc']}`",
        f"- **Mode** : `{metrics['mode']}` (`{metrics['model']}`)",
        f"- **Jeu de test** : {metrics['dataset_size']} cas synthetiques (`data/synthetic-dataset/claims.json`)",
        "",
        "## 1. Metriques Decision, Routage et Citations",
        "",
        "| Metrique | Valeur |",
        "| --- | ---: |",
        f"| Exactitude des decisions | **{dr['decision_accuracy'] * 100:.1f} %** |",
        f"| Exactitude du routage (auto / humain / fraude) | **{dr['routing_accuracy'] * 100:.1f} %** |",
        f"| Taux de revue humaine / abstention | {dr['human_review_rate'] * 100:.1f} % |",
        f"| Taux de citations existantes dans l'EvidenceStore | **{dr['citation_existence_rate'] * 100:.1f} %** |",
        f"| Taux de citations invalides (objectif : 0 %) | **{dr['invalid_citation_rate'] * 100:.1f} %** |",
        f"| Rappel des clauses contractuelles attendues | **{dr['required_clause_recall'] * 100:.1f} %** |",
        "",
        "## 2. Metriques Fraude (risque eleve >= 0.60)",
        "",
        f"- **Matrice de confusion** : TP={cm['tp']}, FP={cm['fp']}, TN={cm['tn']}, FN={cm['fn']}",
        f"- **Precision** : {fd['precision'] * 100:.1f} % | **Rappel** : {fd['recall'] * 100:.1f} % | **F1** : {fd['f1'] * 100:.1f} %",
        "",
        "## 3. Exploitation (Latence & Cout estime)",
        "",
        f"- **Latence moyenne** : `{op['mean_latency_ms']} ms`",
        f"- **Latence p95** : `{op['p95_latency_ms']} ms`",
        f"- **Cout moyen estime par dossier** : `${op['mean_estimated_cost_usd']:.6f}` USD",
        "",
        "## 4. Tests de Robustesse (Perturbations)",
        "",
        f"- Fichier manquant -> revue humaine : **{'PASS' if rb['missing_file_routes_to_human'] else 'FAIL'}**",
        f"- Citation inventee rejetee (`citation_invalid`) : **{'PASS' if rb['hallucinated_citation_rejected'] else 'FAIL'}**",
        f"- Dossier entrant invalide (`invalid_input`) : **{'PASS' if rb['invalid_input_handled'] else 'FAIL'}**",
        "",
        "## 5. Detail par Cas",
        "",
        "| Claim ID | Decision | Route | Fraude | Citations | Latence (ms) |",
        "| --- | --- | --- | --- | --- | ---: |",
    ]
    for c in metrics["cases"]:
        cits = ", ".join(c["actual_citations"])
        lines.append(
            f"| `{c['claim_id']}` | `{c['actual_decision']}` | `{c['actual_route']}` | "
            f"{c['fraud_score']} (`{c['actual_fraud_risk']}`) | `{cits}` | {c['latency_ms']} |"
        )
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Run VeriClaim evaluation benchmark.")
    parser.add_argument("--offline", action="store_true", help="Force deterministic offline mode without Gemini API.")
    args = parser.parse_args()

    metrics = run_evaluation(offline=args.offline)
    results_dir = ROOT / "results"
    results_dir.mkdir(exist_ok=True)

    json_path = results_dir / "evaluation-metrics.json"
    md_path = results_dir / "evaluation-report.md"
    json_path.write_text(json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8")
    md_path.write_text(_render_markdown_report(metrics), encoding="utf-8")

    dr = metrics["decision_and_routing"]
    op = metrics["operational"]
    print("=" * 72)
    print(f"VeriClaim Evaluation | Mode: {metrics['mode']} ({metrics['model']})")
    print("=" * 72)
    print(f"Decision accuracy      : {dr['decision_accuracy'] * 100:.1f}%")
    print(f"Routing accuracy       : {dr['routing_accuracy'] * 100:.1f}%")
    print(f"Citation validity rate : {dr['citation_existence_rate'] * 100:.1f}% (invalid: {dr['invalid_citation_rate'] * 100:.1f}%)")
    print(f"Required clause recall : {dr['required_clause_recall'] * 100:.1f}%")
    print(f"Latency mean / p95     : {op['mean_latency_ms']} ms / {op['p95_latency_ms']} ms")
    print(f"Estimated cost / claim : ${op['mean_estimated_cost_usd']:.6f} USD")
    print(f"\nRapports generes :\n  - {json_path}\n  - {md_path}")


if __name__ == "__main__":
    main()
