"""Deterministic evaluation of the official 4 synthetic claims and degraded perturbations.

Programmatically discovers synthetic fixtures from ``data/synthetic-dataset/`` without
modifying any source file or hardcoding claim-specific business rules.
"""

from __future__ import annotations

import json
import tempfile
import time
import tracemalloc
from pathlib import Path
from typing import Any

import psutil
from PIL import Image

from vericlaim.agents.image_analysis import ImageAnalysisAgent
from vericlaim.agents.pdf_analysis import PDFAnalysisAgent
from vericlaim.ingestion import load_synthetic_claim
from vericlaim.orchestration.orchestrator import AgentOrchestrator
from vericlaim.orchestration.pipeline import ClaimPipelineResult, ClaimsPipeline
from vericlaim.schemas.claim import AttachmentRef
from vericlaim.schemas.multimodal_contracts import BoundingBox, ImageAnalysisOutput

from .metrics import audit_citation_integrity, summarize_latencies_ms

REPO_ROOT = Path(__file__).resolve().parents[2]
SYNTHETIC_DIR = REPO_ROOT / "data" / "synthetic-dataset"
CLAIMS_JSON_PATH = SYNTHETIC_DIR / "claims.json"
POLICIES_JSON_PATH = SYNTHETIC_DIR / "policies.json"
EXPECTED_RESULTS_PATH = SYNTHETIC_DIR / "expected-results.json"


def discover_synthetic_claim_ids(claims_path: Path = CLAIMS_JSON_PATH) -> list[str]:
    """Programmatically read claim IDs from the official synthetic claims fixture."""
    raw = json.loads(claims_path.read_text(encoding="utf-8"))
    return [str(entry["claim_id"]) for entry in raw]


def load_expected_results(
    expected_path: Path = EXPECTED_RESULTS_PATH,
) -> dict[str, dict[str, Any]]:
    """Load official organizer expected-results.json keyed by claim_id."""
    raw = json.loads(expected_path.read_text(encoding="utf-8"))
    return {str(entry["claim_id"]): dict(entry) for entry in raw}


def serialize_claim_result_bundle(
    result: ClaimPipelineResult,
    *,
    latency_ms: float,
) -> dict[str, Any]:
    """Serialize a ClaimPipelineResult to the canonical results/claims/<id>.json format."""
    fd = result.final_decision
    return {
        "claim_id": result.claim_id,
        "execution_mode": "deterministic",
        "early_exit_mode": result.early_exit_mode,
        "early_exit_used": result.early_exit_used,
        "decision_basis": result.decision_basis,
        "pipeline_latency_ms": round(latency_ms, 2),
        "evaluator_output": result.to_evaluator_dict(),
        "final_decision": fd.model_dump(mode="json"),
        "coverage_assessment": result.coverage_assessment.model_dump(mode="json"),
        "fraud_assessment": result.fraud_assessment.model_dump(mode="json"),
        "final_analysis": (
            result.final_analysis.model_dump(mode="json")
            if result.final_analysis is not None
            else None
        ),
        "evidence_store": result.evidence_store.model_dump(mode="json"),
        "image_outputs": [img.model_dump(mode="json") for img in result.image_outputs],
        "pdf_outputs": [pdf.model_dump(mode="json") for pdf in result.pdf_outputs],
    }


def serialize_example_decision(result: ClaimPipelineResult) -> dict[str, Any]:
    """Serialize evaluator-compatible example-decision.json from a real pipeline execution."""
    fd = result.final_decision
    ev = result.to_evaluator_dict()
    return {
        "claim_id": fd.claim_id,
        "decision": ev["decision"],
        "coverage_decision": fd.coverage_decision,
        "coverage_determinacy": fd.coverage_determinacy,
        "route": ev["route"],
        "final_route": fd.final_route,
        "fraud_risk": fd.fraud_risk,
        "fraud_score": None,
        "fraud_signals": list(fd.fraud_signals),
        "eligible_amount_eur": fd.eligible_amount_eur,
        "deductible_eur": fd.deductible_eur,
        "citations": ev["citations"],
        "evidence_ids": list(fd.evidence_ids),
        "clause_ids": list(fd.all_clause_ids),
        "needs_human_review": ev["needs_human_review"],
        "coherence_passed": fd.coherence_passed,
        "recommended_action": fd.recommended_action,
        "explanation": fd.explanation,
        "execution_mode": "deterministic",
        "policy_id": fd.policy_id,
        "policy_source_revision": fd.policy_source_revision,
    }


def _evaluate_degraded_perturbations() -> list[dict[str, Any]]:
    """Run controlled degraded & false-positive safety perturbations through ClaimsPipeline."""
    results: list[dict[str, Any]] = []

    class _FakeFalsePositiveBackend:
        model_name = "mock-yolo11m-false-positive"
        model_version = "eval-perturbation"

        def supports_extension(self, extension: str) -> bool:
            return extension.lower() in {".jpg", ".jpeg", ".png", ".webp"}

        def analyze(self, image_path: Path, *, source_ref: str) -> ImageAnalysisOutput:
            return ImageAnalysisOutput(
                source_ref=source_ref,
                detected_damage=True,
                damage_type="shattered_glass",
                vehicle_zone="zone non identifiee",
                severity="unknown",
                bounding_boxes=[
                    BoundingBox(
                        x_min=0.2,
                        y_min=0.25,
                        x_max=0.6,
                        y_max=0.55,
                        label="shattered_glass",
                        confidence=0.94,
                    )
                ],
                confidence=0.94,
                summary="Unverified candidate detection (shattered_glass, score 0.94); vehicle zone unverified.",
                status="analyzed",
                model_name=self.model_name,
                model_version=self.model_version,
                warnings=[
                    "Model detections are unverified candidates, not confirmed physical damage."
                ],
            )

    base_claim = load_synthetic_claim("CLM-SYN-001", CLAIMS_JSON_PATH, POLICIES_JSON_PATH)

    with tempfile.TemporaryDirectory(prefix="vericlaim_eval_perturb_") as tmp_dir:
        tmp = Path(tmp_dir)

        # 1. Corrupt PDF
        corrupt_pdf = tmp / "corrupt.pdf"
        corrupt_pdf.write_bytes(b"NOT_A_VALID_PDF_PAYLOAD_0000")
        corrupt_claim = base_claim.model_copy(
            update={
                "claim_id": "CLM-PERTURB-CORRUPT-PDF",
                "attachments": [
                    AttachmentRef(
                        attachment_type="pdf",
                        original_path="corrupt.pdf",
                        resolved_path=corrupt_pdf,
                        exists=True,
                        filename="corrupt.pdf",
                    )
                ],
            }
        )
        t0 = time.perf_counter()
        res_corrupt = ClaimsPipeline(early_exit_mode="shadow").run(corrupt_claim)
        lat_corrupt = (time.perf_counter() - t0) * 1000.0
        results.append(
            {
                "scenario": "corrupt_pdf",
                "claim_id": res_corrupt.claim_id,
                "specialist_status": (
                    res_corrupt.pdf_outputs[0].status if res_corrupt.pdf_outputs else "none"
                ),
                "reflection_decision": (
                    res_corrupt.final_analysis.reflection_decision
                    if res_corrupt.final_analysis
                    else None
                ),
                "coverage_decision": res_corrupt.final_decision.coverage_decision,
                "fraud_risk": res_corrupt.final_decision.fraud_risk,
                "fraud_signals_count": len(res_corrupt.final_decision.fraud_signals),
                "final_route": res_corrupt.final_decision.final_route,
                "coherence_passed": res_corrupt.final_decision.coherence_passed,
                "latency_ms": round(lat_corrupt, 3),
                "safe_human_review": (
                    res_corrupt.final_decision.final_route == "human_review"
                    and len(res_corrupt.final_decision.fraud_signals) == 0
                ),
            }
        )

        # 2. Scanned image-only PDF without OCR backend
        scanned_pdf = tmp / "scanned_no_ocr.pdf"
        img = Image.new("RGB", (400, 300), color="white")
        img.save(scanned_pdf, "PDF")
        scanned_claim = base_claim.model_copy(
            update={
                "claim_id": "CLM-PERTURB-SCANNED-NO-OCR",
                "attachments": [
                    AttachmentRef(
                        attachment_type="pdf",
                        original_path="scanned_no_ocr.pdf",
                        resolved_path=scanned_pdf,
                        exists=True,
                        filename="scanned_no_ocr.pdf",
                    )
                ],
            }
        )
        no_ocr_orchestrator = AgentOrchestrator(pdf_agent=PDFAnalysisAgent(ocr_backend=None))
        t0 = time.perf_counter()
        res_scanned = ClaimsPipeline(
            orchestrator=no_ocr_orchestrator, early_exit_mode="shadow"
        ).run(scanned_claim)
        lat_scanned = (time.perf_counter() - t0) * 1000.0
        results.append(
            {
                "scenario": "scanned_pdf_without_ocr",
                "claim_id": res_scanned.claim_id,
                "specialist_status": (
                    res_scanned.pdf_outputs[0].status if res_scanned.pdf_outputs else "none"
                ),
                "is_scanned": (
                    res_scanned.pdf_outputs[0].is_scanned if res_scanned.pdf_outputs else None
                ),
                "ocr_applied": (
                    res_scanned.pdf_outputs[0].ocr_applied if res_scanned.pdf_outputs else None
                ),
                "reflection_decision": (
                    res_scanned.final_analysis.reflection_decision
                    if res_scanned.final_analysis
                    else None
                ),
                "coverage_decision": res_scanned.final_decision.coverage_decision,
                "fraud_risk": res_scanned.final_decision.fraud_risk,
                "fraud_signals_count": len(res_scanned.final_decision.fraud_signals),
                "final_route": res_scanned.final_decision.final_route,
                "coherence_passed": res_scanned.final_decision.coherence_passed,
                "latency_ms": round(lat_scanned, 3),
                "safe_human_review": (
                    res_scanned.final_decision.final_route == "human_review"
                    and len(res_scanned.final_decision.fraud_signals) == 0
                ),
            }
        )

        # 3. Missing all attachments
        missing_claim = base_claim.model_copy(
            update={
                "claim_id": "CLM-PERTURB-NO-ATTACHMENTS",
                "attachments": [],
            }
        )
        t0 = time.perf_counter()
        res_missing = ClaimsPipeline(early_exit_mode="shadow").run(missing_claim)
        lat_missing = (time.perf_counter() - t0) * 1000.0
        results.append(
            {
                "scenario": "missing_all_attachments",
                "claim_id": res_missing.claim_id,
                "specialist_status": "no_attachments",
                "reflection_decision": (
                    res_missing.final_analysis.reflection_decision
                    if res_missing.final_analysis
                    else None
                ),
                "coverage_decision": res_missing.final_decision.coverage_decision,
                "fraud_risk": res_missing.final_decision.fraud_risk,
                "fraud_signals_count": len(res_missing.final_decision.fraud_signals),
                "final_route": res_missing.final_decision.final_route,
                "coherence_passed": res_missing.final_decision.coherence_passed,
                "latency_ms": round(lat_missing, 3),
                "safe_human_review": (
                    res_missing.final_decision.final_route == "human_review"
                    and len(res_missing.final_decision.fraud_signals) == 0
                ),
            }
        )

        # 4. High-confidence raster false positive with unverified zone & unknown severity
        fp_photo = tmp / "clean_fp.jpg"
        Image.new("RGB", (320, 240), color=(210, 215, 220)).save(fp_photo, "JPEG")
        fp_claim = base_claim.model_copy(
            update={
                "claim_id": "CLM-PERTURB-FALSE-POSITIVE-IMG",
                "attachments": [
                    AttachmentRef(
                        attachment_type="image",
                        original_path="clean_fp.jpg",
                        resolved_path=fp_photo,
                        exists=True,
                        filename="clean_fp.jpg",
                    )
                ],
            }
        )
        fp_orchestrator = AgentOrchestrator(
            image_agent=ImageAnalysisAgent(backend=_FakeFalsePositiveBackend())
        )
        t0 = time.perf_counter()
        res_fp = ClaimsPipeline(orchestrator=fp_orchestrator, early_exit_mode="shadow").run(
            fp_claim
        )
        lat_fp = (time.perf_counter() - t0) * 1000.0
        results.append(
            {
                "scenario": "high_confidence_raster_false_positive",
                "claim_id": res_fp.claim_id,
                "specialist_status": (
                    res_fp.image_outputs[0].status if res_fp.image_outputs else "none"
                ),
                "reflection_decision": (
                    res_fp.final_analysis.reflection_decision
                    if res_fp.final_analysis
                    else None
                ),
                "coverage_decision": res_fp.final_decision.coverage_decision,
                "fraud_risk": res_fp.final_decision.fraud_risk,
                "fraud_signals_count": len(res_fp.final_decision.fraud_signals),
                "final_route": res_fp.final_decision.final_route,
                "coherence_passed": res_fp.final_decision.coherence_passed,
                "latency_ms": round(lat_fp, 3),
                "safe_human_review": (
                    res_fp.final_decision.final_route == "human_review"
                    and len(res_fp.final_decision.fraud_signals) == 0
                ),
            }
        )

    return results


def run_synthetic_pipeline_evaluation(
    *,
    repeats: int = 10,
    write_claim_outputs: bool = False,
    results_dir: Path | None = None,
) -> dict[str, Any]:
    """Execute deterministic ClaimsPipeline across all discovered synthetic fixtures."""
    if repeats < 1:
        raise ValueError("repeats must be >= 1")

    claim_ids = discover_synthetic_claim_ids()
    expected_map = load_expected_results()
    pipeline = ClaimsPipeline(early_exit_mode="shadow")

    process = psutil.Process()
    rss_before_mb = process.memory_info().rss / (1024 * 1024)
    tracemalloc.start()

    per_claim: list[dict[str, Any]] = []
    all_latencies_ms: list[float] = []
    latest_results: dict[str, tuple[ClaimPipelineResult, float]] = {}

    for claim_id in claim_ids:
        claim_latencies: list[float] = []
        last_result: ClaimPipelineResult | None = None
        for _ in range(repeats):
            t0 = time.perf_counter()
            res = pipeline.run_from_synthetic_claim(
                claim_id, CLAIMS_JSON_PATH, POLICIES_JSON_PATH
            )
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            claim_latencies.append(elapsed_ms)
            all_latencies_ms.append(elapsed_ms)
            last_result = res

        assert last_result is not None
        latest_results[claim_id] = (last_result, claim_latencies[0])
        fd = last_result.final_decision
        expected = expected_map.get(claim_id, {})
        citation_audit = audit_citation_integrity(last_result)

        expected_clauses = list(expected.get("required_citations", []))
        actual_clauses = list(fd.all_clause_ids)
        missing_required_clauses = [c for c in expected_clauses if c not in actual_clauses]
        extra_clauses = [c for c in actual_clauses if c not in expected_clauses]

        coverage_match = fd.coverage_decision == expected.get("coverage_decision")
        fraud_match = fd.fraud_risk == expected.get("fraud_risk")
        route_match = fd.final_route == expected.get("route")
        required_clauses_present = len(missing_required_clauses) == 0
        exact_clauses_match = set(actual_clauses) == set(expected_clauses)

        per_claim.append(
            {
                "claim_id": claim_id,
                "policy_id": fd.policy_id,
                "actual": {
                    "coverage_decision": fd.coverage_decision,
                    "coverage_determinacy": fd.coverage_determinacy,
                    "fraud_risk": fd.fraud_risk,
                    "final_route": fd.final_route,
                    "eligible_amount_eur": fd.eligible_amount_eur,
                    "deductible_eur": fd.deductible_eur,
                    "evidence_ids": list(fd.evidence_ids),
                    "clause_ids": actual_clauses,
                    "fraud_signals": list(fd.fraud_signals),
                    "reason_codes": list(fd.reason_codes),
                    "reflection_decision": (
                        last_result.final_analysis.reflection_decision
                        if last_result.final_analysis
                        else None
                    ),
                },
                "expected": {
                    "coverage_decision": expected.get("coverage_decision"),
                    "fraud_risk": expected.get("fraud_risk"),
                    "route": expected.get("route"),
                    "required_citations": expected_clauses,
                },
                "comparison": {
                    "coverage_match": coverage_match,
                    "fraud_risk_match": fraud_match,
                    "route_match": route_match,
                    "required_clauses_present": required_clauses_present,
                    "exact_clauses_match": exact_clauses_match,
                    "missing_required_clauses": missing_required_clauses,
                    "extra_clauses": extra_clauses,
                    "overall_outcome_match": coverage_match and fraud_match and route_match,
                },
                "citation_integrity": citation_audit,
                "latency_ms": summarize_latencies_ms(claim_latencies),
            }
        )

    _, peak_traced_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    rss_after_mb = process.memory_info().rss / (1024 * 1024)

    # Aggregate counts (numerators and denominators)
    n_claims = len(per_claim)
    total_ev_cited = sum(c["citation_integrity"]["evidence_citations_total"] for c in per_claim)
    total_ev_valid = sum(c["citation_integrity"]["evidence_citations_valid"] for c in per_claim)
    total_ev_invalid = sum(c["citation_integrity"]["evidence_citations_invalid"] for c in per_claim)
    total_cl_cited = sum(c["citation_integrity"]["clause_citations_total"] for c in per_claim)
    total_cl_valid = sum(c["citation_integrity"]["clause_citations_valid"] for c in per_claim)
    total_cl_invalid = sum(c["citation_integrity"]["clause_citations_invalid"] for c in per_claim)
    total_val_failures = sum(c["citation_integrity"]["validation_failure_count"] for c in per_claim)
    total_coh_failures = sum(c["citation_integrity"]["coherence_failure_count"] for c in per_claim)
    na_isolation_passed = sum(
        1 for c in per_claim if c["citation_integrity"]["not_applicable_isolation_passed"]
    )

    perturbations = _evaluate_degraded_perturbations()

    if write_claim_outputs:
        target_results = results_dir or (REPO_ROOT / "results")
        claims_out_dir = target_results / "claims"
        claims_out_dir.mkdir(parents=True, exist_ok=True)
        for claim_id, (res, first_lat_ms) in latest_results.items():
            bundle = serialize_claim_result_bundle(res, latency_ms=first_lat_ms)
            (claims_out_dir / f"{claim_id}.json").write_text(
                json.dumps(bundle, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
        if "CLM-SYN-001" in latest_results:
            ex_res, _ = latest_results["CLM-SYN-001"]
            (target_results / "example-decision.json").write_text(
                json.dumps(serialize_example_decision(ex_res), indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )

    return {
        "evaluation_type": "controlled_synthetic_scenario_pack",
        "dataset": "data/synthetic-dataset/ (4 official organizer synthetic claims)",
        "pipeline_mode": "deterministic_offline_shadow_early_exit",
        "repeats_per_claim": repeats,
        "claims_evaluated": n_claims,
        "agreement_summary": {
            "coverage_decision": {
                "matches": sum(1 for c in per_claim if c["comparison"]["coverage_match"]),
                "total": n_claims,
                "rate": round(
                    sum(1 for c in per_claim if c["comparison"]["coverage_match"]) / n_claims, 4
                ),
            },
            "fraud_risk_band": {
                "matches": sum(1 for c in per_claim if c["comparison"]["fraud_risk_match"]),
                "total": n_claims,
                "rate": round(
                    sum(1 for c in per_claim if c["comparison"]["fraud_risk_match"]) / n_claims, 4
                ),
            },
            "final_route": {
                "matches": sum(1 for c in per_claim if c["comparison"]["route_match"]),
                "total": n_claims,
                "rate": round(
                    sum(1 for c in per_claim if c["comparison"]["route_match"]) / n_claims, 4
                ),
            },
            "required_clauses_present": {
                "matches": sum(
                    1 for c in per_claim if c["comparison"]["required_clauses_present"]
                ),
                "total": n_claims,
                "rate": round(
                    sum(1 for c in per_claim if c["comparison"]["required_clauses_present"])
                    / n_claims,
                    4,
                ),
            },
            "exact_clause_set_match": {
                "matches": sum(1 for c in per_claim if c["comparison"]["exact_clauses_match"]),
                "total": n_claims,
                "rate": round(
                    sum(1 for c in per_claim if c["comparison"]["exact_clauses_match"]) / n_claims,
                    4,
                ),
            },
            "overall_outcome_match": {
                "matches": sum(1 for c in per_claim if c["comparison"]["overall_outcome_match"]),
                "total": n_claims,
                "rate": round(
                    sum(1 for c in per_claim if c["comparison"]["overall_outcome_match"])
                    / n_claims,
                    4,
                ),
            },
        },
        "citation_integrity_totals": {
            "evidence_citations_total": total_ev_cited,
            "evidence_citations_valid": total_ev_valid,
            "evidence_citations_invalid": total_ev_invalid,
            "valid_evidence_citation_rate": (
                round(total_ev_valid / total_ev_cited, 6) if total_ev_cited else None
            ),
            "clause_citations_total": total_cl_cited,
            "clause_citations_valid": total_cl_valid,
            "clause_citations_invalid": total_cl_invalid,
            "valid_clause_citation_rate": (
                round(total_cl_valid / total_cl_cited, 6) if total_cl_cited else None
            ),
            "validation_failures": total_val_failures,
            "validation_evaluated": n_claims,
            "coherence_failures": total_coh_failures,
            "coherence_evaluated": n_claims,
            "not_applicable_isolation_passed": na_isolation_passed,
            "not_applicable_isolation_total": n_claims,
        },
        "operational_performance": {
            "all_runs_latency_ms": summarize_latencies_ms(all_latencies_ms),
            "rss_before_mb": round(rss_before_mb, 2),
            "rss_after_mb": round(rss_after_mb, 2),
            "rss_delta_mb": round(rss_after_mb - rss_before_mb, 2),
            "python_tracemalloc_peak_kb": round(peak_traced_bytes / 1024.0, 2),
        },
        "per_claim": per_claim,
        "degraded_perturbations": perturbations,
        "statistical_fraud_benchmark": {
            "status": "not_evaluated",
            "reason": (
                "Only 4 scenario-based development claims exist in data/synthetic-dataset/; "
                "precision, recall, F1, and confusion matrix require an independent labeled fraud dataset."
            ),
        },
    }
