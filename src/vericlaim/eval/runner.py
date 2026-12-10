"""Reproducible evaluation runner computing decision, fraud, citation, and latency/cost metrics."""

from __future__ import annotations

import json
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from vericlaim.config import Settings, get_settings
from vericlaim.eval.held_out_cases import EvalCaseSpec, build_held_out_and_perturbation_cases
from vericlaim.eval.rag_benchmark import run_scaled_rag_benchmark
from vericlaim.orchestrator import VeriClaimOrchestrator
from vericlaim.schemas.decision import PipelineResult
from vericlaim.schemas.evidence_store import SourceType
from vericlaim.telemetry import export_eval_markdown, export_eval_pdf

_SYNTHETIC_EXPECTED_FIELDS: dict[str, dict[str, Any]] = {
    "CLM-SYN-001": {
        "incident_date": "2026-11-17",
        "amount_eur": 1850.0,
        "zone": "portiere avant gauche",
        "deductible_eur": 300.0,
    },
    "CLM-SYN-002": {
        "incident_date": "2026-11-20",
        "amount_eur": None,
        "zone": None,
        "deductible_eur": 500.0,
    },
    "CLM-SYN-003": {
        "incident_date": "2026-11-25",
        "amount_eur": 1850.0,
        "zone": "portiere avant gauche",
        "deductible_eur": 750.0,
    },
    "CLM-SYN-004": {
        "incident_date": "2026-11-28",
        "amount_eur": 1850.0,
        "zone": "portiere avant gauche",
        "deductible_eur": 0.0,
    },
}


def _load_synthetic_specs(settings: Settings) -> list[EvalCaseSpec]:
    syn_dir = settings.synthetic_dir
    with (syn_dir / "claims.json").open("r", encoding="utf-8") as ch:
        claims = json.load(ch)
    with (syn_dir / "policies.json").open("r", encoding="utf-8") as ph:
        policies = {p["policy_id"]: p for p in json.load(ph)}
    with (syn_dir / "expected-results.json").open("r", encoding="utf-8") as eh:
        expected_map = {item["claim_id"]: item for item in json.load(eh)}

    specs: list[EvalCaseSpec] = []
    for claim in claims:
        cid = claim["claim_id"]
        exp = expected_map[cid]
        fmeta = _SYNTHETIC_EXPECTED_FIELDS.get(cid, {})
        specs.append(
            EvalCaseSpec(
                suite="synthetic_dev",
                claim_id=cid,
                raw_claim=claim,
                policies_by_id=policies,
                base_dir=syn_dir,
                expected_decision=exp["coverage_decision"],
                expected_route=exp["route"],
                expected_fraud_risk=exp["fraud_risk"],
                required_citations=exp["required_citations"],
                expected_incident_date=fmeta.get("incident_date"),
                expected_amount_eur=fmeta.get("amount_eur"),
                expected_zone=fmeta.get("zone"),
                expected_deductible_eur=fmeta.get("deductible_eur"),
            )
        )
    return specs


def _extract_actual_fields(res: PipelineResult) -> dict[str, Any]:
    store = res.evidence_store
    if store is None:
        return {
            "incident_date": None,
            "amount_eur": None,
            "zone": None,
            "deductible_eur": None,
            "pdf_extraction_method": None,
        }
    inc_date: str | None = None
    amount_eur: float | None = None
    zone: str | None = None
    deductible_eur: float | None = None
    pdf_method: str | None = None

    for item in store.evidences:
        if (
            item.source_type == SourceType.FORM
            and "incident_date" in item.attributes
            and inc_date is None
        ):
            inc_date = str(item.attributes["incident_date"])
        elif item.source_type == SourceType.PDF:
            if "amount_eur" in item.attributes and amount_eur is None:
                val = item.attributes["amount_eur"]
                if isinstance(val, (int, float)):
                    amount_eur = float(val)
            if (
                "damaged_zone" in item.attributes
                and item.attributes["damaged_zone"]
                and zone is None
            ):
                zone = str(item.attributes["damaged_zone"]).lower().strip()
            if "extraction_method" in item.attributes and pdf_method is None:
                pdf_method = str(item.attributes["extraction_method"])
        elif item.source_type == SourceType.CONTRACT and "deductible_eur" in item.attributes:
            dval = item.attributes["deductible_eur"]
            if isinstance(dval, (int, float)) and deductible_eur is None:
                deductible_eur = float(dval)

    if zone is None:
        for item in store.evidences:
            if (
                item.source_type == SourceType.IMAGE
                and item.attributes.get("damage_detected") is True
            ):
                zval = item.attributes.get("zone")
                if isinstance(zval, str) and zval not in {"", "undetermined", "vehicule"}:
                    zone = zval.lower().strip()
                    break

    return {
        "incident_date": inc_date,
        "amount_eur": amount_eur,
        "zone": zone,
        "deductible_eur": deductible_eur,
        "pdf_extraction_method": pdf_method,
    }


def _values_match(field_name: str, expected: Any, actual: Any) -> bool:
    if expected is None and actual is None:
        return True
    if expected is None or actual is None:
        return False
    if field_name in {"amount_eur", "deductible_eur"}:
        return abs(float(expected) - float(actual)) <= 0.5
    if field_name == "zone":
        exp_s = str(expected).lower().strip()
        act_s = str(actual).lower().strip()
        return exp_s == act_s or exp_s in act_s or act_s in exp_s
    return str(expected).strip() == str(actual).strip()


def _compute_field_metrics(
    extraction_rows: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    fields = ("incident_date", "amount_eur", "zone", "deductible_eur")
    out: dict[str, dict[str, Any]] = {}
    for fname in fields:
        tp = fp = fn = tn = 0
        for row in extraction_rows:
            exp = row["expected"][fname]
            act = row["actual"][fname]
            if exp is not None and act is not None:
                if _values_match(fname, exp, act):
                    tp += 1
                else:
                    fp += 1
                    fn += 1
            elif exp is None and act is not None:
                fp += 1
            elif exp is not None and act is None:
                fn += 1
            else:
                tn += 1
        total = tp + fp + fn + tn
        exact_acc = (tp + tn) / total if total else 0.0
        prec = tp / (tp + fp) if (tp + fp) > 0 else 1.0
        rec = tp / (tp + fn) if (tp + fn) > 0 else 1.0
        out[fname] = {
            "evaluated": len(extraction_rows),
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "tn": tn,
            "exact_match_accuracy": round(exact_acc, 4),
            "precision": round(prec, 4),
            "recall": round(rec, 4),
        }
    return out


def _compute_threshold_sensitivity(
    case_rows: list[dict[str, Any]],
    thresholds: tuple[float, ...] = (0.40, 0.55, 0.70),
) -> list[dict[str, Any]]:
    table: list[dict[str, Any]] = []
    n = len(case_rows)
    for thr in thresholds:
        tp = fp = fn = tn = 0
        flagged = 0
        for r in case_rows:
            exp_high = r["expected_fraud_risk"] == "high"
            act_high = float(r["fraud_score"]) >= thr
            if act_high:
                flagged += 1
            if exp_high and act_high:
                tp += 1
            elif not exp_high and act_high:
                fp += 1
            elif exp_high and not act_high:
                fn += 1
            else:
                tn += 1
        prec = tp / (tp + fp) if (tp + fp) > 0 else 1.0
        rec = tp / (tp + fn) if (tp + fn) > 0 else 1.0
        f1 = 2 * prec * rec / (prec + rec) if (prec + rec) > 0 else 0.0
        table.append(
            {
                "threshold": thr,
                "tp": tp,
                "fp": fp,
                "fn": fn,
                "tn": tn,
                "precision": round(prec, 4),
                "recall": round(rec, 4),
                "f1": round(f1, 4),
                "fraud_review_rate": round(flagged / n if n else 0.0, 4),
            }
        )
    return table


class EvaluationRunner:
    """Runs synthetic_dev + separate held_out + OCR + borderline + 25-clause RAG benchmarks."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    async def run(self, *, export_artifacts: bool = False) -> dict[str, Any]:
        """Execute all suites and compute accuracy, F1, extraction, RAG@4, and latency."""
        orchestrator = VeriClaimOrchestrator(settings=self.settings, persist=False)
        specs = _load_synthetic_specs(self.settings)

        with tempfile.TemporaryDirectory() as tmp:
            held_specs = build_held_out_and_perturbation_cases(
                Path(tmp),
                self.settings.sample_claim_path.parent,
            )
            all_specs = specs + held_specs

            case_rows: list[dict[str, Any]] = []
            extraction_rows: list[dict[str, Any]] = []
            latencies: list[float] = []
            stage_buckets: dict[str, dict[str, Any]] = {}
            total_cost = 0.0
            total_retries = 0
            tp = fp = fn = tn = 0

            for spec in all_specs:
                res = await orchestrator.process_raw_payload(
                    spec.raw_claim,
                    base_dir=spec.base_dir,
                    policies_by_id=spec.policies_by_id,
                    contract_path=self.settings.default_contract_path,
                )
                d = res.decision
                decision_ok = d.decision.value == spec.expected_decision
                route_ok = d.route.value == spec.expected_route

                cit_ok = True
                if spec.required_citations:
                    cit_ok = bool(
                        res.citation_validation and res.citation_validation.valid
                    ) and all(req in d.citations for req in spec.required_citations)
                error_ok = (
                    True
                    if spec.expected_error_state is None
                    else spec.expected_error_state in [e.value for e in res.error_states]
                )

                extracted = _extract_actual_fields(res)
                ocr_ok = (
                    True
                    if not spec.expects_ocr
                    else extracted["pdf_extraction_method"] == "tesseract_ocr"
                )
                if spec.expected_incident_date is not None:
                    extraction_rows.append(
                        {
                            "expected": {
                                "incident_date": spec.expected_incident_date,
                                "amount_eur": spec.expected_amount_eur,
                                "zone": spec.expected_zone,
                                "deductible_eur": spec.expected_deductible_eur,
                            },
                            "actual": extracted,
                        }
                    )

                exp_high = spec.expected_fraud_risk == "high"
                act_high = d.fraud_risk.value == "high"
                if exp_high and act_high:
                    tp += 1
                elif not exp_high and act_high:
                    fp += 1
                elif exp_high and not act_high:
                    fn += 1
                else:
                    tn += 1

                latencies.append(res.total_latency_ms)
                total_cost += res.total_cost_usd
                total_retries += res.schema_retries

                for st in res.stage_telemetry:
                    base_stage = st.stage.split(":", 1)[0]
                    bucket = stage_buckets.setdefault(
                        base_stage,
                        {
                            "runs": 0,
                            "errors": 0,
                            "llm_calls": 0,
                            "latencies": [],
                            "providers": set(),
                        },
                    )
                    bucket["runs"] += 1
                    if st.status != "ok":
                        bucket["errors"] += 1
                    if st.used_llm:
                        bucket["llm_calls"] += 1
                    if st.routed_via:
                        bucket["providers"].add(st.routed_via)
                    bucket["latencies"].append(st.latency_ms)

                case_rows.append(
                    {
                        "suite": spec.suite,
                        "claim_id": spec.claim_id,
                        "is_core_benchmark": spec.is_core_benchmark,
                        "expected_decision": spec.expected_decision,
                        "actual_decision": d.decision.value,
                        "decision_ok": decision_ok,
                        "expected_route": spec.expected_route,
                        "actual_route": d.route.value,
                        "route_ok": route_ok,
                        "expected_fraud_risk": spec.expected_fraud_risk,
                        "actual_fraud_risk": d.fraud_risk.value,
                        "fraud_score": d.fraud_score,
                        "required_citations": spec.required_citations,
                        "actual_citations": d.citations,
                        "citations_valid": cit_ok,
                        "error_states": [e.value for e in res.error_states],
                        "error_ok": error_ok,
                        "pdf_extraction_method": extracted["pdf_extraction_method"],
                        "ocr_ok": ocr_ok,
                        "latency_ms": res.total_latency_ms,
                        "cost_usd": res.total_cost_usd,
                    }
                )

        n = len(case_rows)
        decision_acc = sum(1 for r in case_rows if r["decision_ok"]) / n if n else 0.0
        route_acc = sum(1 for r in case_rows if r["route_ok"]) / n if n else 0.0
        core_rows = [r for r in case_rows if r["is_core_benchmark"]]
        core_route_acc = (
            sum(1 for r in core_rows if r["route_ok"]) / len(core_rows) if core_rows else 0.0
        )
        invalid_cit_rate = sum(1 for r in case_rows if not r["citations_valid"]) / n if n else 0.0
        human_escalations = sum(
            1 for r in case_rows if r["actual_route"] in {"human_review", "fraud_review"}
        )

        precision = tp / (tp + fp) if (tp + fp) > 0 else 1.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 1.0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0

        held_rows = [r for r in case_rows if r["suite"] != "synthetic_dev"]
        held_core_rows = [r for r in held_rows if r["is_core_benchmark"]]
        held_route_acc = (
            sum(1 for r in held_core_rows if r["route_ok"]) / len(held_core_rows)
            if held_core_rows
            else 0.0
        )

        field_metrics = _compute_field_metrics(extraction_rows)
        mean_field_acc = (
            sum(m["exact_match_accuracy"] for m in field_metrics.values()) / len(field_metrics)
            if field_metrics
            else 0.0
        )
        threshold_sensitivity = _compute_threshold_sensitivity(case_rows)
        rag_benchmark = await run_scaled_rag_benchmark(llm_client=orchestrator.llm_client, top_k=4)
        ocr_rows = [r for r in case_rows if r["suite"] == "ocr_scanned_pdf"]
        ocr_pass_rate = sum(1 for r in ocr_rows if r["ocr_ok"]) / len(ocr_rows) if ocr_rows else 0.0

        stage_breakdown = {
            name: {
                "runs": info["runs"],
                "errors": info["errors"],
                "error_rate": round(info["errors"] / info["runs"], 4) if info["runs"] else 0.0,
                "llm_calls": info["llm_calls"],
                "mean_latency_ms": round(float(np.mean(info["latencies"])), 2),
                "p95_latency_ms": round(float(np.percentile(info["latencies"], 95)), 2),
                "providers": sorted(info["providers"]),
            }
            for name, info in sorted(stage_buckets.items())
        }

        report: dict[str, Any] = {
            "generated_at": datetime.now(UTC).isoformat(),
            "mode": "online_llm" if self.settings.use_online_llm else "deterministic_offline",
            "fraud_threshold_default": self.settings.fraud_review_threshold,
            "summary": {
                "total_cases": n,
                "synthetic_dev_cases": len(specs),
                "held_out_and_perturbation_cases": len(held_rows),
                "decision_accuracy": round(decision_acc, 4),
                "route_accuracy": round(route_acc, 4),
                "core_route_accuracy": round(core_route_acc, 4),
                "held_out_route_accuracy": round(held_route_acc, 4),
                "human_review_rate": round(human_escalations / n if n else 0.0, 4),
                "invalid_citation_rate": round(invalid_cit_rate, 4),
                "fraud_precision": round(precision, 4),
                "fraud_recall": round(recall, 4),
                "fraud_f1": round(f1, 4),
                "mean_field_exact_accuracy": round(mean_field_acc, 4),
                "ocr_scanned_pdf_pass_rate": round(ocr_pass_rate, 4),
                "rag_25_clauses_recall_at_4": rag_benchmark["recall_at_4"],
                "rag_25_clauses_precision_at_4": rag_benchmark["precision_at_4"],
                "schema_retries": total_retries,
                "mean_latency_ms": round(float(np.mean(latencies)) if latencies else 0.0, 2),
                "p95_latency_ms": round(
                    float(np.percentile(latencies, 95)) if latencies else 0.0, 2
                ),
                "mean_cost_usd": round(total_cost / n if n else 0.0, 6),
            },
            "fraud_confusion_matrix": {"tp": tp, "fp": fp, "fn": fn, "tn": tn},
            "threshold_sensitivity": threshold_sensitivity,
            "field_extraction_metrics": field_metrics,
            "rag_benchmark": rag_benchmark,
            "stage_breakdown": stage_breakdown,
            "known_limits": [
                (
                    "Vision locale YOLO11s-seg ONNX (CPU) oriente les cas sans dommage "
                    "detecte ou classes fragiles (scratch) en revue humaine (Clause C-03)."
                ),
                (
                    "La transcription audio binaire (.wav/.mp3) requiert FreeLLMAPI ASR "
                    "ou transcript compagnon."
                ),
                (
                    "Un score de fraude >= 0.55 reste indicatif et exige une revue humaine "
                    "(Clause C-04) ; des cas limites (0.40-0.65) illustrent le compromis FP/FN."
                ),
                (
                    "Le pack public contient 4 cas synthetiques ; les jeux held-out, OCR et "
                    "borderline sont egalement synthetiques."
                ),
            ],
            "cases": case_rows,
        }

        if export_artifacts:
            self.settings.results_dir.mkdir(parents=True, exist_ok=True)
            if self.settings.use_online_llm:
                stem = "eval_report_online"
                if not (self.settings.results_dir / "eval_report.json").exists():
                    (self.settings.results_dir / "eval_report.json").write_text(
                        json.dumps(report, indent=2, ensure_ascii=False),
                        encoding="utf-8",
                    )
            else:
                stem = "eval_report"
            json_out = self.settings.results_dir / f"{stem}.json"
            json_out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
            export_eval_markdown(report, self.settings.results_dir / f"{stem}.md")
            export_eval_pdf(report, self.settings.results_dir / f"{stem}.pdf")

        return report
