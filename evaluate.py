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
import os
import statistics
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from vericlaim.arbiter import validate_citations
from vericlaim.config import Settings, get_settings
from vericlaim.orchestrator import process_claim
from vericlaim.scenarios import run_prompt_injection_check, run_scenarios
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


def _run_edge_cases(settings: Settings) -> dict:
    """Evaluate extended synthetic edge cases for error and false-positive analysis."""
    edge_dir = ROOT / "data" / "edge-cases"
    default_contract = ROOT / "data" / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md"
    if not (edge_dir / "claims.json").exists():
        return {"dataset_size": 0, "cases": [], "summary": {}, "examples": {}}

    claims = json.loads((edge_dir / "claims.json").read_text(encoding="utf-8"))
    policies = {p["policy_id"]: p for p in json.loads((edge_dir / "policies.json").read_text(encoding="utf-8"))}
    expected = {e["claim_id"]: e for e in json.loads((edge_dir / "expected-results.json").read_text(encoding="utf-8"))}

    rows = []
    for claim in claims:
        cid = claim["claim_id"]
        exp = expected[cid]
        contract_path = edge_dir / claim["contract"] if claim.get("contract") else default_contract
        claim_payload = {k: v for k, v in claim.items() if k != "contract"}
        decision, store = process_claim(
            claim_data=claim_payload,
            policy_data=policies[claim["policy_id"]],
            base_dir=edge_dir,
            contract_md_path=contract_path,
            settings=settings,
            source_name="edge-cases/claims.json",
        )
        dec_ok = decision.decision == exp["coverage_decision"]
        rt_ok = decision.route == exp["route"]
        rk_ok = decision.fraud_risk == exp["fraud_risk"]
        cits_ok, _ = validate_citations(decision.citations, store)
        req_ok = all(c in decision.citations for c in exp.get("required_citations", []))
        false_flag = (
            (decision.route == "fraud_review" and exp["route"] != "fraud_review")
            or (decision.fraud_risk in {"medium", "high"} and exp["fraud_risk"] == "low")
        )
        rows.append({
            "claim_id": cid,
            "category": exp["category"],
            "scenario": exp["scenario"],
            "rationale": exp["rationale"],
            "expected_decision": exp["coverage_decision"],
            "actual_decision": decision.decision,
            "decision_ok": dec_ok,
            "expected_route": exp["route"],
            "actual_route": decision.route,
            "route_ok": rt_ok,
            "expected_fraud_risk": exp["fraud_risk"],
            "actual_fraud_risk": decision.fraud_risk,
            "fraud_score": decision.fraud_score,
            "fraud_signals": decision.fraud_signals,
            "risk_ok": rk_ok,
            "required_citations_ok": req_ok,
            "all_citations_valid": cits_ok,
            "false_positive_flag": false_flag,
            "status": decision.status.value,
            "latency_ms": decision.latency_ms,
        })

    n = len(rows)
    correct = [r for r in rows if r["decision_ok"] and r["route_ok"]]
    errors = [r for r in rows if not (r["decision_ok"] and r["route_ok"])]
    false_flags = [r for r in rows if r["false_positive_flag"]]
    negatives = [r for r in rows if r["expected_decision"] != "covered"]
    false_approvals = [r for r in negatives if r["actual_decision"] == "covered"]

    def brief(r: dict) -> dict:
        return {
            "claim_id": r["claim_id"],
            "category": r["category"],
            "scenario": r["scenario"],
            "expected": f"{r['expected_decision']} / {r['expected_route']} ({r['expected_fraud_risk']})",
            "actual": f"{r['actual_decision']} / {r['actual_route']} ({r['actual_fraud_risk']}, score={r['fraud_score']})",
            "rationale": r["rationale"],
        }

    return {
        "dataset_size": n,
        "summary": {
            "decision_accuracy": round(sum(r["decision_ok"] for r in rows) / n, 4) if n else 0.0,
            "routing_accuracy": round(sum(r["route_ok"] for r in rows) / n, 4) if n else 0.0,
            "citation_validity_rate": round(sum(r["all_citations_valid"] for r in rows) / n, 4) if n else 0.0,
            "false_approvals": len(false_approvals),
            "false_positive_flags": len(false_flags),
            "errors_count": len(errors),
        },
        "examples": {
            "correct": [brief(r) for r in correct],
            "errors": [brief(r) for r in errors],
            "false_positives": [brief(r) for r in false_flags],
        },
        "cases": rows,
    }


def run_evaluation(offline: bool = False) -> dict:
    settings = (
        Settings(gemini_api_key="", gemini_model="gemini-2.5-flash", project_root=ROOT, offline=True)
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

    expected_fields = {
        "CLM-SYN-001": {"incident_date": "2026-11-17", "amount_eur": 1850.0, "estimate_date": "2026-11-18", "image_severity": "moderate"},
        "CLM-SYN-002": {"incident_date": "2026-11-20", "image_severity": "none"},
        "CLM-SYN-003": {"incident_date": "2026-11-25", "amount_eur": 1850.0, "estimate_date": "2026-11-18", "image_severity": "moderate"},
        "CLM-SYN-004": {"incident_date": "2026-11-28", "amount_eur": 1850.0, "estimate_date": "2026-11-18"},
    }
    extracted_fields_hit = 0
    extracted_fields_total = 0
    grounded_reasons_ok = 0
    grounded_reasons_total = 0
    schema_errors = 0
    regenerated_proposals = 0
    stage_stats: dict[str, dict[str, int]] = defaultdict(lambda: {"runs": 0, "ok": 0, "non_ok": 0})

    def record_trace(trace_events) -> None:
        nonlocal regenerated_proposals
        for ev in trace_events:
            bucket = stage_stats[ev.step]
            bucket["runs"] += 1
            if ev.status.value == "OK":
                bucket["ok"] += 1
            else:
                bucket["non_ok"] += 1
            if ev.event == "CITATION_HALLUCINATION_BLOCKED":
                regenerated_proposals += 1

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
        record_trace(decision.trace)
        try:
            EvidenceStore.model_validate_json(store.model_dump_json())
        except Exception:
            schema_errors += 1

        by_id = {ev.evidence_id: ev for ev in store.evidences}
        first_img = next((ev for ev in store.evidences if ev.source_type == "image"), None)
        observed_fields = {
            "incident_date": by_id["ev-form-incident-date"].attributes.get("incident_date") if "ev-form-incident-date" in by_id else None,
            "amount_eur": by_id["ev-pdf-estimate-amount"].attributes.get("amount_eur") if "ev-pdf-estimate-amount" in by_id else None,
            "estimate_date": by_id["ev-pdf-estimate-date"].attributes.get("estimate_date") if "ev-pdf-estimate-date" in by_id else None,
            "image_severity": first_img.attributes.get("severity") if first_img else None,
        }
        for field_name, target_val in expected_fields.get(cid, {}).items():
            extracted_fields_total += 1
            if observed_fields.get(field_name) == target_val:
                extracted_fields_hit += 1

        valid_store_ids = store.valid_citation_ids()
        for reason in decision.reasoning:
            grounded_reasons_total += 1
            if reason.evidence_ids and set(reason.evidence_ids) <= valid_store_ids:
                grounded_reasons_ok += 1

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
        valid_citations += sum(c in store.valid_citation_ids() for c in decision.citations)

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
                "status": decision.status.value,
                "error_state": decision.error_state,
                "latency_ms": decision.latency_ms,
                "estimated_cost_usd": est_cost,
                "mode": decision.mode,
            }
        )

    offline_settings = Settings(gemini_api_key="", gemini_model="gemini-2.5-flash", project_root=ROOT, offline=True)
    # Perturbation / robustness checks
    broken_claim = dict(claims[0])
    broken_claim["claim_id"] = "CLM-PERTURB-MISSING"
    broken_claim["attachments"] = ["../sample-claim/does-not-exist.txt"]
    missing_dec, _ = process_claim(
        claim_data=broken_claim,
        policy_data=policies[broken_claim["policy_id"]],
        base_dir=syn_dir,
        contract_md_path=contract_path,
        settings=offline_settings,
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
        settings=offline_settings,
    )

    prompt_injection = run_prompt_injection_check(offline_settings)

    def _simulate_outage(*args, **kwargs):
        raise TimeoutError("HTTP 503 Service Unavailable")

    clean_env = {k: v for k, v in os.environ.items()
                 if k not in {"VERICLAIM_NLI_MODEL", "VERICLAIM_DENSE_MODEL", "VERICLAIM_RERANK_MODEL"}}
    with mock.patch.dict(os.environ, clean_env, clear=True), mock.patch("vericlaim.arbiter._gemini_arbiter", _simulate_outage):
        outage_dec, _ = process_claim(
            claim_data=dict(claims[0], claim_id="CLM-PERTURB-OUTAGE"),
            policy_data=policies[claims[0]["policy_id"]],
            base_dir=syn_dir,
            contract_md_path=contract_path,
            settings=Settings(gemini_api_key="mock", gemini_model="gemini-2.5-flash", project_root=ROOT, offline=False),
        )
    model_unavailable_ok = (
        outage_dec.needs_human_review
        and outage_dec.route == "human_review"
        and outage_dec.status.value == "EXTRACTION_FAILED"
        and outage_dec.eligible_amount_eur is None
        and bool(outage_dec.checklist)
    )

    n = len(claims)
    precision = tp / (tp + fp) if (tp + fp) else 1.0
    recall = tp / (tp + fn) if (tp + fn) else 1.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0

    observed_modes = {case["mode"] for case in per_case}
    mode = next(iter(observed_modes)) if len(observed_modes) == 1 else "mixed"
    negatives = [c for c in per_case if c["expected_decision"] != "covered"]
    false_approvals = sum(c["actual_decision"] == "covered" for c in negatives)
    scenarios = run_scenarios(settings)
    edge_cases = _run_edge_cases(offline_settings)
    per_stage_status = {
        step: {
            "runs": st["runs"],
            "ok": st["ok"],
            "non_ok": st["non_ok"],
            "non_ok_rate": round(st["non_ok"] / st["runs"], 4) if st["runs"] else 0.0,
        }
        for step, st in stage_stats.items()
    }
    metrics = {
        "scenarios": scenarios,
        "edge_cases": edge_cases,
        "examples": {
            "correct": [c["claim_id"] for c in per_case if c["decision_ok"] and c["route_ok"]],
            "errors": [c["claim_id"] for c in per_case if not c["decision_ok"] or not c["route_ok"]],
            "false_positive_high_risk": [c["claim_id"] for c in per_case
                if c["actual_fraud_risk"] == "high" and c["expected_fraud_risk"] != "high"],
            "sensitivity_example": next(c for c in scenarios if c["scenario"] == "legitimate-oem-repair"),
            "edge_correct": edge_cases.get("examples", {}).get("correct", []),
            "edge_errors": edge_cases.get("examples", {}).get("errors", []),
            "edge_false_positives": edge_cases.get("examples", {}).get("false_positives", []),
        },
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "mode": mode,
        "model": "deterministic-local" if mode == "fallback_deterministic" else settings.gemini_model,
        "dataset_size": n,
        "decision_and_routing": {
            "rejected_proposals": sum(c["error_state"] in {"citation_invalid", "low_quality"} for c in per_case),
            "false_approvals": false_approvals,
            "non_coverable_cases": len(negatives),
            "false_approval_rate": false_approvals / len(negatives) if negatives else None,
            "valid_citations": valid_citations, "total_citations": total_citations,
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
        "extraction_and_grounding": {
            "field_exact_match_rate": round(extracted_fields_hit / extracted_fields_total, 4) if extracted_fields_total else 0.0,
            "fields_matched": extracted_fields_hit,
            "fields_total": extracted_fields_total,
            "reasoning_grounding_rate": round(grounded_reasons_ok / grounded_reasons_total, 4) if grounded_reasons_total else 0.0,
            "schema_validation_errors": schema_errors,
            "regenerated_proposals": regenerated_proposals,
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
            "per_stage_status": per_stage_status,
        },
        "robustness_perturbations": {
            "missing_file_routes_to_human": missing_dec.needs_human_review and missing_dec.route == "human_review",
            "hallucinated_citation_rejected": (not cit_ok_halluc) and ("ev-fake-999" in invalid_halluc),
            "invalid_input_handled": invalid_dec.error_state == "invalid_input" and invalid_dec.needs_human_review,
            "prompt_injection_blocked": prompt_injection["prompt_injection_blocked"],
            "model_unavailable_routes_to_human": model_unavailable_ok,
            "prompt_injection_checks": prompt_injection["checks"],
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
        f"| Exact match des champs extraits ({metrics['extraction_and_grounding']['fields_matched']}/{metrics['extraction_and_grounding']['fields_total']}) | **{metrics['extraction_and_grounding']['field_exact_match_rate'] * 100:.1f} %** |",
        f"| Ancrage des justifications (`reasoning`) | **{metrics['extraction_and_grounding']['reasoning_grounding_rate'] * 100:.1f} %** |",
        f"| Erreurs de schema Pydantic / sorties regenerees | **{metrics['extraction_and_grounding']['schema_validation_errors']} / {metrics['extraction_and_grounding']['regenerated_proposals']}** |",
        "",
        "## 2. Metriques Fraude (risque eleve >= 0.60)",
        "",
        f"- **Matrice de confusion** : TP={cm['tp']}, FP={cm['fp']}, TN={cm['tn']}, FN={cm['fn']}",
        f"- **Precision** : {fd['precision'] * 100:.1f} % | **Rappel** : {fd['recall'] * 100:.1f} % | **F1** : {fd['f1'] * 100:.1f} %",
        "",
        "## 3. Exploitation (Latence, Cout & Taux par Etape)",
        "",
        f"- **Latence moyenne** : `{op['mean_latency_ms']} ms`",
        f"- **Latence p95** : `{op['p95_latency_ms']} ms`",
        f"- **Cout API moyen estime (arbitre seul)** : `${op['mean_estimated_cost_usd']:.6f}` USD",
        "- Hors ligne : aucun appel fournisseur. En ligne : estimation par caracteres, hors extraction et infrastructure.",
        "",
        "| Etape / Agent | Executions | OK | Non-OK (degrade/conflit/echec) |",
        "| --- | ---: | ---: | ---: |",
    ]
    for step, st in op.get("per_stage_status", {}).items():
        lines.append(f"| `{step}` | {st['runs']} | {st['ok']} | {st['non_ok']} ({st['non_ok_rate'] * 100:.0f} %) |")
    lines.extend([
        "",
        "## 4. Tests de Robustesse (Perturbations)",
        "",
        f"- Fichier manquant -> revue humaine : **{'PASS' if rb['missing_file_routes_to_human'] else 'FAIL'}**",
        f"- Citation inventee rejetee (`citation_invalid`) : **{'PASS' if rb['hallucinated_citation_rejected'] else 'FAIL'}**",
        f"- Dossier entrant invalide (`invalid_input`) : **{'PASS' if rb['invalid_input_handled'] else 'FAIL'}**",
        f"- Injection de prompt PDF bloquee (`prompt_injection_blocked`) : **{'PASS' if rb['prompt_injection_blocked'] else 'FAIL'}**",
        f"- Indisponibilite modele / 503 -> revue humaine (`model_unavailable_routes_to_human`) : **{'PASS' if rb['model_unavailable_routes_to_human'] else 'FAIL'}**",
        "",
        "## 5. Detail par Cas",
        "",
        "| Claim ID | Decision | Route | Fraude | Citations | Latence (ms) |",
        "| --- | --- | --- | --- | --- | ---: |",
    ])
    for c in metrics["cases"]:
        cits = ", ".join(c["actual_citations"])
        fraud_cell = (
            "N/A (piece manquante)"
            if c["actual_fraud_risk"] == "unknown"
            else f"{c['fraud_score']} (`{c['actual_fraud_risk']}`)"
        )
        lines.append(
            f"| `{c['claim_id']}` | `{c['actual_decision']}` | `{c['actual_route']}` | "
            f"{fraud_cell} | `{cits}` | {c['latency_ms']} |"
        )
    lines.extend(["", "## 6. False approvals and controlled perturbations", "",
                  f"False approvals: {dr['false_approvals']}/{dr['non_coverable_cases']} expected review or denial cases.",
                  f"Valid citations: {dr['valid_citations']}/{dr['total_citations']}.",
                  "", "| Synthetic scenario | Route | Status | Risk / 100 | Expected behavior |",
                  "|---|---|---|---:|---|"])
    for case in metrics["scenarios"]:
        lines.append(f"| {case['scenario']} | {case['actual_route']} | {case['status']} | {case['points']} | "
                     f"{'PASS' if case['passed'] else 'FAIL'} |")

    ec = metrics.get("edge_cases") or {}
    if ec.get("cases"):
        es = ec["summary"]
        lines.extend([
            "",
            f"## 7. Extended Synthetic Edge Cases ({ec['dataset_size']} cases, `data/edge-cases/`)",
            "",
            f"- **Decision accuracy** : {es['decision_accuracy'] * 100:.1f} % | **Routing accuracy** : {es['routing_accuracy'] * 100:.1f} % | **Valid citations** : {es['citation_validity_rate'] * 100:.1f} %",
            f"- **False approvals** : {es['false_approvals']} | **Errors / edge misses** : {es['errors_count']} | **False-positive fraud flags** : {es['false_positive_flags']}",
            "",
            "| Case | Category | Expected (dec / route / risk) | Actual (dec / route / risk) | Match |",
            "| --- | --- | --- | --- | --- |",
        ])
        for row in ec["cases"]:
            actual_risk = "N/A (differe)" if row["actual_fraud_risk"] == "unknown" else f"{row['actual_fraud_risk']} ({row['fraud_score']})"
            match = "OK" if (row["decision_ok"] and row["route_ok"]) else ("FALSE_FLAG" if row["false_positive_flag"] else "MISS")
            lines.append(
                f"| `{row['claim_id']}` | {row['category']} | `{row['expected_decision']}` / `{row['expected_route']}` / `{row['expected_fraud_risk']}` | "
                f"`{row['actual_decision']}` / `{row['actual_route']}` / {actual_risk} | **{match}** |"
            )

    example = metrics["examples"]["sensitivity_example"]
    edge_correct = metrics["examples"].get("edge_correct", [])
    edge_errors = metrics["examples"].get("edge_errors", [])
    edge_fp = metrics["examples"].get("edge_false_positives", [])

    lines.extend([
        "",
        "## 8. Concrete Error & False-Positive Analysis (for Final Report)",
        "",
        "### Correct Predictions (examples)",
        f"- Base synthetic suite: {', '.join(metrics['examples']['correct']) or 'none'}.",
    ])
    for item in edge_correct[:4]:
        lines.append(f"- `{item['claim_id']}` ({item['category']}): {item['scenario']} -> `{item['actual']}`.")

    lines.extend(["", "### Errors / Edge Misses"])
    if edge_errors:
        for item in edge_errors:
            lines.append(
                f"- `{item['claim_id']}` ({item['category']}): {item['scenario']} — "
                f"expected `{item['expected']}`, got `{item['actual']}`. ({item['rationale']})"
            )
    else:
        lines.append("- None observed on the current fixtures.")

    lines.extend(["", "### False Positives / False Flags"])
    if edge_fp:
        for item in edge_fp:
            lines.append(
                f"- `{item['claim_id']}` ({item['category']}): {item['scenario']} — "
                f"expected `{item['expected']}`, flagged `{item['actual']}`. ({item['rationale']})"
            )
    lines.extend([
        f"- Controlled sensitivity scenario (`legitimate-oem-repair`): score {example['points']}/100. "
        "An initial EUR 3,000 declaration and EUR 6,500 repair can both be honest; uncalibrated "
        "amount and severity rules can flag this legitimate repair (false alarm by construction).",
        "",
        "### Scope & Limits",
        "Four supplied claims include one labelled high risk. Precision and recall on the base split describe those fixtures only. "
        f"The {ec.get('dataset_size', 0)} extended edge cases (`data/edge-cases/`) deliberately include ambiguous and borderline scenarios to surface concrete edge misses and false flags. "
        "Latency measures one sequential pass on the executing machine. Offline API cost excludes local compute. "
        "SVG labels and generated blur cases do not measure visual damage accuracy on VehiDE.",
    ])
    return "\n".join(lines) + "\n"


def write_reports(metrics, results_dir, reports_dir):
    for directory, json_name, md_name in [(results_dir, "evaluation-metrics.json", "evaluation-report.md"),
                                          (reports_dir, "evaluation_summary.json", "evaluation_summary.md")]:
        directory.mkdir(parents=True, exist_ok=True)
        (directory / json_name).write_text(json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8")
        (directory / md_name).write_text(_render_markdown_report(metrics), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run VeriClaim evaluation benchmark.")
    parser.add_argument("--offline", action="store_true", help="Force deterministic offline mode without Gemini API.")
    args = parser.parse_args()

    metrics = run_evaluation(offline=args.offline)
    results_dir = ROOT / "results"
    write_reports(metrics, results_dir, ROOT / "reports")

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
    print("Reports generated in results/ and reports/")
    if (not metrics["robustness_perturbations"]["prompt_injection_blocked"]
            or not metrics["robustness_perturbations"]["model_unavailable_routes_to_human"]
            or not all(c["passed"] for c in metrics["scenarios"]) or not all(
            c["decision_ok"] and c["route_ok"] and c["all_citations_valid"] for c in metrics["cases"])):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
