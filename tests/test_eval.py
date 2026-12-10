import json
import subprocess
import sys
from hashlib import sha256

import pymupdf
import pytest

from scripts.build_report import build_pdfs, validate_metrics
from vericlaim.agents.ocr import available_languages
from vericlaim.config import DATA_DIR, REPO_ROOT
from vericlaim.eval import compute_threshold_sweep, evaluate_split, run_evaluation


HELDOUT = DATA_DIR / "heldout"
CHART_NAMES = {"confusion_matrix", "threshold_sweep", "image_ablation", "latency_breakdown"}


@pytest.fixture(scope="module")
def evaluation(tmp_path_factory):
    output_dir = tmp_path_factory.mktemp("evaluation")
    metrics = run_evaluation(output_dir=output_dir, generate_charts=True)
    return output_dir, metrics


def test_metrics_match_frozen_baseline(evaluation):
    output_dir, metrics = evaluation
    assert validate_metrics(metrics) is metrics
    assert json.loads((output_dir / "metrics.json").read_text(encoding="utf-8")) == metrics

    metadata = metrics["metadata"]
    assert metadata["heldout_manifest_sha256"] == sha256((HELDOUT / "MANIFEST.sha256").read_bytes()).hexdigest()
    assert metadata["api_cost_eur"] == 0.0
    assert metadata["offline_verified"] is True

    dev, heldout = (metrics["splits"][name] for name in ("dev", "heldout"))
    assert dev["case_count"] == 4
    assert dev["decision_accuracy"] == dev["route_accuracy"] == 1.0
    assert dev["invalid_citation_rate"] == 0.0
    assert dev["fraud_review_metrics"]["f1"] == 1.0
    assert dev["extraction_accuracy"] == 1.0
    assert dev["ocr_accuracy"] is None
    assert [case["extraction_exact"] for case in metrics["per_case"]["dev"]] == [True, None, True, True]

    ocr_available = "eng" in available_languages()
    assert heldout["case_count"] == 32
    assert heldout["decision_accuracy"] == heldout["route_accuracy"] == (1.0 if ocr_available else 31 / 32)
    assert heldout["invalid_citation_rate"] == 0.0
    assert heldout["ocr_accuracy"] == float(ocr_available)
    assert heldout["extraction_accuracy"] == (1.0 if ocr_available else 26 / 27)
    assert heldout["fraud_review_metrics"] == {
        "precision": 1.0, "recall": 1.0, "f1": 1.0, "tp": 9, "fp": 0, "tn": 23, "fn": 0,
    }
    assert heldout["confusion_matrix"] == {
        "labels": ["covered", "not_covered", "undetermined"],
        "matrix": [[10, 0, 0] if ocr_available else [9, 0, 1], [0, 4, 0], [0, 0, 18]],
    }
    assert dev["stage_failures"] == {
        "intake": 0, "document_extraction": 0, "image_analysis": 0, "citation_validation": 0,
    }
    # Expected degradations are counted per agent: truncated PDF 015 and non-estimate PDF 017, empty PDF 016.
    heldout_stages = dict(heldout["stage_failures"])
    documents = heldout_stages.pop("document_extraction")
    assert (documents == 2) if ocr_available else (documents >= 2)  # without OCR the scanned PDF 018 degrades too
    assert heldout_stages == {"intake": 1, "image_analysis": 0, "citation_validation": 0}
    by_id = {case["claim_id"]: case for case in metrics["per_case"]["heldout"]}
    assert by_id["CLM-HOLD-015"]["stage_failures"] == by_id["CLM-HOLD-017"]["stage_failures"] == [
        "document_extraction"]
    assert by_id["CLM-HOLD-016"]["stage_failures"] == ["intake"]
    assert metrics["error_analysis"]["false_positives"] == metrics["error_analysis"]["false_negatives"] == []
    mismatches = {"CLM-HOLD-028", "CLM-HOLD-030", "CLM-HOLD-032"}
    if not ocr_available:
        mismatches.add("CLM-HOLD-018")
    assert {case["claim_id"] for case in metrics["citation_mismatches"]} == mismatches
    assert heldout["citation_exact_accuracy"] == (32 - len(mismatches)) / 32

    with_image, without_image = (metrics["image_ablation"][name] for name in ("with_image", "without_image"))
    assert with_image["ablation_sensitive_caught"] == with_image["ablation_sensitive_total"] == 3
    assert without_image["ablation_sensitive_total"] == 3
    assert without_image["ablation_sensitive_caught"] == 0
    assert with_image["ab_agreement_rate"] == 1.0
    assert without_image["ab_agreement_rate"] is None
    assert without_image["fraud_review_f1"] == pytest.approx(7 / 8)

    sweep = metrics["threshold_sweep"]
    assert {0.30, 0.60, 0.70} <= {row["threshold"] for row in sweep}
    assert all(row[key] is None or 0.0 <= row[key] <= 1.0 for row in sweep for key in ("precision", "recall", "f1"))


def test_threshold_sweep_uses_inclusive_cutoffs_and_triage_eligibility():
    def case(score, *, needs_review, risk="medium", decision="undetermined"):
        return {
            "fraud_score": score, "needs_fraud_review": needs_review,
            "predicted_fraud_risk": risk, "predicted_decision": decision,
        }

    cases = [
        case(0.60, needs_review=True),
        case(0.35, needs_review=True),
        case(0.60, needs_review=False),
        case(0.90, needs_review=True, risk="unknown"),
        case(0.90, needs_review=False, decision="not_covered"),
    ]
    assert compute_threshold_sweep(cases, (0.60, 0.70)) == [
        {"threshold": 0.60, "precision": 0.5, "recall": 0.5, "f1": 0.5, "fp": 1, "fn": 1, "flagged": 2},
        {"threshold": 0.70, "precision": None, "recall": 0.0, "f1": 0.0, "fp": 0, "fn": 2, "flagged": 0},
    ]
    assert compute_threshold_sweep([], (0.60,)) == [
        {"threshold": 0.60, "precision": None, "recall": None, "f1": None, "fp": 0, "fn": 0, "flagged": 0},
    ]


def test_unavailable_ocr_counts_as_an_extraction_miss():
    labels = json.loads((HELDOUT / "labels.json").read_text(encoding="utf-8"))
    metrics, cases = evaluate_split(
        HELDOUT / "claims.json", HELDOUT / "policies.json", labels,
        allowed_root=HELDOUT, use_image=False, ocr_lang="vericlaim_nonexistent_language",
    )
    scan, = (case for case in cases if case["ocr_dependent"])
    assert scan["expected_decision"] == "covered"
    assert scan["predicted_decision"] == "undetermined"
    assert scan["predicted_route"] == "human_review"
    assert scan["extraction_exact"] is False
    assert metrics["ocr_accuracy"] == 0.0
    assert metrics["extraction_accuracy"] == 26 / 27


def test_report_embeds_all_chart_outputs_and_has_two_slides(evaluation):
    output_dir, metrics = evaluation
    assert set(metrics["charts"]) == CHART_NAMES
    chart_digests = set()
    for name, path in metrics["charts"].items():
        assert path == f"charts/{name}.png"
        png = (output_dir / path).read_bytes()
        assert png.startswith(b"\x89PNG\r\n\x1a\n")
        pixmap = pymupdf.Pixmap(png)
        assert pixmap.width >= 800 and pixmap.height >= 400
        # PDF stores the color pixels separately from the PNG's alpha channel.
        pixels = pymupdf.Pixmap(pixmap, 0) if pixmap.alpha else pixmap
        chart_digests.add(pixels.digest)

    report, slides = build_pdfs(output_dir / "metrics.json", output_dir / "report", charts_dir=output_dir)
    assert report.name == "VeriClaim_Report.pdf"
    assert slides.name == "VeriClaim_Slides.pdf"
    with pymupdf.open(report) as pdf:
        images = {image["digest"] for page in pdf for image in page.get_image_info(hashes=True)}
        assert chart_digests <= images
    with pymupdf.open(slides) as pdf:
        assert len(pdf) == 2


def test_cli_writes_metrics_without_charts(tmp_path):
    result = subprocess.run(
        [sys.executable, "-m", "vericlaim.eval", "--output-dir", str(tmp_path), "--no-charts"],
        cwd=REPO_ROOT, text=True, capture_output=True, check=True,
    )
    assert "Frozen held-out" in result.stdout
    assert str(tmp_path / "metrics.json") in result.stdout
    metrics = validate_metrics(json.loads((tmp_path / "metrics.json").read_text(encoding="utf-8")))
    assert "charts" not in metrics
    assert not (tmp_path / "charts").exists()
