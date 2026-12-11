"""Offline unit and integration tests for scripts/evaluation/ tooling."""

from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from scripts.evaluation.metrics import (
    compute_cer,
    compute_wer,
    levenshtein_distance,
    summarize_latencies_ms,
)
from scripts.evaluation.pdf_ocr_eval import evaluate_digital_pdf_extraction
from scripts.evaluation.pipeline_eval import (
    discover_synthetic_claim_ids,
    load_expected_results,
    run_synthetic_pipeline_evaluation,
)
from scripts.evaluation.vision_eval import (
    evaluate_svg_fixtures,
    inspect_local_ground_truth_annotations,
)


def test_levenshtein_cer_and_wer_exact_and_edits() -> None:
    assert levenshtein_distance("kitten", "sitting") == 3
    assert compute_cer("Montant: 1850 EUR", "Montant:   1850 EUR")["cer"] == 0.0
    assert compute_wer("Montant: 1850 EUR", "Montant: 1850 EUR")["wer"] == 0.0

    cer_sub = compute_cer("abcd", "abxd")
    assert cer_sub["edit_distance"] == 1
    assert cer_sub["reference_length"] == 4
    assert cer_sub["cer"] == 0.25

    wer_sub = compute_wer("one two three four", "one two X four")
    assert wer_sub["edit_distance"] == 1
    assert wer_sub["reference_length"] == 4
    assert wer_sub["wer"] == 0.25

    assert compute_cer("", "abc")["cer"] is None
    assert compute_wer("", "abc")["wer"] is None


def test_summarize_latencies_omits_p95_for_small_samples() -> None:
    small = summarize_latencies_ms([10.0, 20.0, 30.0, 40.0])
    assert small["sample_count"] == 4
    assert small["mean_ms"] == 25.0
    assert small["median_ms"] == 25.0
    assert small["min_ms"] == 10.0
    assert small["max_ms"] == 40.0
    assert small["p95_ms"] is None

    large = summarize_latencies_ms([float(i) for i in range(1, 21)])
    assert large["sample_count"] == 20
    assert large["p95_ms"] == 19.0


def test_synthetic_pipeline_evaluation_discovers_fixtures_and_audits_citations() -> None:
    claim_ids = discover_synthetic_claim_ids()
    assert claim_ids == ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"]
    expected = load_expected_results()
    assert set(expected.keys()) == set(claim_ids)

    report = run_synthetic_pipeline_evaluation(repeats=1, write_claim_outputs=False)
    assert report["claims_evaluated"] == 4
    assert report["agreement_summary"]["coverage_decision"]["matches"] == 3
    assert report["agreement_summary"]["fraud_risk_band"]["matches"] == 4
    assert report["agreement_summary"]["final_route"]["matches"] == 3

    cit = report["citation_integrity_totals"]
    assert cit["evidence_citations_total"] == 25
    assert cit["evidence_citations_valid"] == 25
    assert cit["evidence_citations_invalid"] == 0
    assert cit["clause_citations_total"] == 6
    assert cit["clause_citations_valid"] == 6
    assert cit["clause_citations_invalid"] == 0
    assert cit["validation_failures"] == 0
    assert cit["coherence_failures"] == 0
    assert cit["not_applicable_isolation_passed"] == 4

    pert = report["degraded_perturbations"]
    assert len(pert) == 4
    assert all(p["safe_human_review"] is True for p in pert)
    assert report["statistical_fraud_benchmark"]["status"] == "not_evaluated"


def test_digital_pdf_evaluation_runs_offline_cleanly() -> None:
    dig = evaluate_digital_pdf_extraction(repeats=1)
    assert dig["aggregate_field_extraction"]["matched"] == 19
    assert dig["aggregate_field_extraction"]["total"] == 19
    assert dig["document_type_accuracy"] == {"matched": 4, "total": 4}
    assert dig["page_reference_accuracy"] == {"matched": 4, "total": 4}
    assert dig["missing_field_detection_accuracy"] == {"matched": 4, "total": 4}
    assert dig["error_handling_accuracy"] == {"handled_honestly": 5, "total": 5}
    assert dig["extraction_failures"] == 0


def test_vision_ground_truth_inventory_and_svg_fixtures() -> None:
    gt = inspect_local_ground_truth_annotations()
    assert gt["ground_truth_available"] is False
    svg = evaluate_svg_fixtures(repeats=1)
    assert svg["fixtures_evaluated"] == 3
    assert all(item["status"] in {"analyzed", "no_damage_detected"} for item in svg["fixtures"])
