from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

import pymupdf
import pytest

from scripts.build_report import build_pdfs, render_report_html, render_slides_html, validate_metrics


@pytest.fixture
def metrics():
    """Synthetic generator inputs so these tests do not require evaluation outputs."""
    return {
        "metadata": {
            "generated_at": "2026-12-10T18:00:00Z",
            "git_commit": "cafe1234" * 5,
            "heldout_manifest_sha256": "86ab" * 16,
            "heldout_commit": "abc123de" * 5,
            "pipeline_version": "0.1.0-test",
            "api_cost_eur": 0.0,
            "offline_verified": True,
        },
        "splits": {
            "dev": {
                "case_count": 4,
                "decision_accuracy": 1.0,
                "route_accuracy": 0.75,
                "human_review_rate": 0.5,
                "fraud_review_rate": 0.25,
                "invalid_citation_rate": 0.0,
                "extraction_accuracy": 0.875,
                "ocr_accuracy": None,
                "retrieval_recall_at_k": {"k": 2, "recall": 0.75},
                "fraud_review_metrics": {
                    "precision": 1.0, "recall": 1.0, "f1": 1.0, "tp": 1, "fp": 0, "tn": 3, "fn": 0,
                },
                "confusion_matrix": {"labels": ["covered", "not_covered", "undetermined"],
                                     "matrix": [[1, 0, 0], [0, 1, 0], [0, 0, 2]]},
                "latency_ms": {"p50": 6.125, "p95": 18.25, "mean": 10.75},
                "stage_failures": {"document_extraction": 0, "schema_validation": 0.0},
            },
            "heldout": {
                "case_count": 32,
                "decision_accuracy": 0.9375,
                "route_accuracy": 0.84375,
                "human_review_rate": 0.3125,
                "fraud_review_rate": 0.125,
                "invalid_citation_rate": 0.0,
                "extraction_accuracy": 0.96875,
                "ocr_accuracy": 0.625,
                "retrieval_recall_at_k": {"k": 3, "recall": 0.875},
                "fraud_review_metrics": {
                    "precision": 0.75, "recall": 0.6, "f1": 2 / 3, "tp": 3, "fp": 1, "tn": 26, "fn": 2,
                },
                "confusion_matrix": {"labels": ["covered", "not_covered", "undetermined"],
                                     "matrix": [[10, 0, 1], [0, 6, 0], [1, 0, 14]]},
                "latency_ms": {"p50": 19.375, "p95": 163.625, "mean": 32.875},
                "stage_failures": {"document_extraction": 2, "image_analysis": 0.1875},
            },
        },
        "threshold_sweep": [
            {"threshold": 0.30, "precision": 0.5, "recall": 1.0, "f1": 2 / 3, "fp": 5, "fn": 0, "flagged": 10},
            {"threshold": 0.40, "precision": 0.625, "recall": 1.0, "f1": 10 / 13, "fp": 3, "fn": 0, "flagged": 8},
            {"threshold": 0.50, "precision": 2 / 3, "recall": 0.8, "f1": 8 / 11, "fp": 2, "fn": 1, "flagged": 6},
            {"threshold": 0.60, "precision": 0.75, "recall": 0.6, "f1": 2 / 3, "fp": 1, "fn": 2, "flagged": 4},
            {"threshold": 0.70, "precision": 1.0, "recall": 0.2, "f1": 1 / 3, "fp": 0, "fn": 4, "flagged": 1},
        ],
        "image_ablation": {
            "with_image": {
                "decision_accuracy": 0.9375, "route_accuracy": 0.84375, "fraud_review_f1": 2 / 3,
                "ablation_sensitive_caught": 4, "ablation_sensitive_total": 5, "ab_agreement_rate": 0.875,
            },
            "without_image": {
                "decision_accuracy": 0.90625, "route_accuracy": 0.78125, "fraud_review_f1": 0.5,
                "ablation_sensitive_caught": 2, "ablation_sensitive_total": 5, "ab_agreement_rate": None,
            },
        },
        "error_analysis": {
            "false_positives": [{
                "claim_id": "CLM-TEST-FP", "expected": "human_review", "predicted": "fraud_review",
                "reason": "A benign date mismatch triggered a referral.",
            }],
            "false_negatives": [{
                "claim_id": "CLM-TEST-FN", "expected": "fraud_review", "predicted": "automatic",
                "reason": "The documents agreed despite a missed image conflict.",
            }],
            "unmeasured_errors": ["Glare on wet panels", "Unfamiliar estimate templates"],
        },
    }


@pytest.fixture
def metrics_path(tmp_path, metrics):
    path = tmp_path / "metrics.json"
    path.write_text(json.dumps(metrics), encoding="utf-8")
    return path


def test_validate_accepts_complete_evaluator_payload(metrics):
    assert validate_metrics(metrics) == metrics


def test_validate_lists_missing_required_field_paths(metrics):
    del metrics["metadata"]
    del metrics["image_ablation"]
    del metrics["splits"]["dev"]["route_accuracy"]
    del metrics["splits"]["dev"]["retrieval_recall_at_k"]["k"]
    del metrics["splits"]["heldout"]
    with pytest.raises(ValueError) as raised:
        validate_metrics(metrics)
    message = str(raised.value)
    for field in ("metadata", "image_ablation", "splits.dev.route_accuracy",
                  "splits.dev.retrieval_recall_at_k.k", "splits.heldout"):
        assert f"{field} is required" in message


@pytest.mark.parametrize("value", [True, "0.9", float("nan"), float("inf"), 1.1])
def test_validate_rejects_invalid_rates(metrics, value):
    metrics["splits"]["dev"]["decision_accuracy"] = value
    with pytest.raises(ValueError, match=r"splits\.dev\.decision_accuracy"):
        validate_metrics(metrics)


def test_validate_requires_sweep_endpoints_and_operating_cutoff(metrics):
    del metrics["threshold_sweep"][3:]
    with pytest.raises(ValueError, match=r"missing threshold 0\.60.*missing threshold 0\.70"):
        validate_metrics(metrics)


def test_validate_rejects_wrong_confusion_matrix_dimensions(metrics):
    metrics["splits"]["heldout"]["confusion_matrix"]["matrix"][0].pop()
    with pytest.raises(ValueError, match=r"splits\.heldout\.confusion_matrix\.matrix"):
        validate_metrics(metrics)


def test_html_escapes_user_data_and_keeps_measurements(metrics):
    payload = '<script>alert("test & inspect")</script>'
    metrics["error_analysis"]["false_positives"][0]["reason"] = payload
    metrics["error_analysis"]["unmeasured_errors"].append(payload)
    metrics["splits"]["dev"]["stage_failures"]["<stage>"] = 1
    metrics["metadata"]["pipeline_version"] = "<b>testing</b>"
    report = render_report_html(metrics)
    slides = render_slides_html(metrics)

    for page in (report, slides):
        assert "<script>" not in page
        assert '&lt;script&gt;alert(&quot;test &amp; inspect&quot;)&lt;/script&gt;' in page
        assert "93.75%" in page
        assert "84.38%" in page
        assert "0%" in page
        assert "CLM-TEST-FP" in page
    for value in (
        "87.5% at k=3", "75% at k=2", "62.5%", "96.88%", "31.25%", "12.5%",
        "75%", "60%", "66.67%", "26", "10", "14", "0.60", "0.70",
        "6.12", "18.25", "10.75", "19.38", "163.62", "32.88", "18.75%",
        "2 cases", "Not measured", "€0.00", "&lt;stage&gt;", "&lt;b&gt;testing&lt;/b&gt;",
    ):
        assert value in report
    assert "+6.25 pp" in slides
    assert "+3.12 pp" in slides
    assert "Glare on wet panels" in slides


def test_outputs_follow_nonzero_citation_rate_cost_and_offline_flag(metrics):
    metrics["splits"]["heldout"]["invalid_citation_rate"] = 0.03125
    metrics["metadata"].update(api_cost_eur=2.35, offline_verified=False)
    for html in (render_report_html(metrics), render_slides_html(metrics)):
        assert "3.12%" in html
        assert "€2.35" in html
        assert "unverified" in html.lower()


@pytest.mark.parametrize(("extra", "label"), [(1, "item"), (2, "items")])
def test_slide_counts_additional_unmeasured_items(metrics, extra, label):
    metrics["error_analysis"]["unmeasured_errors"] = [f"Limitation {i}" for i in range(3 + extra)]
    slides = render_slides_html(metrics)
    assert f"{extra} more unmeasured {label} in the report." in slides
    assert "Limitation 2" in slides
    assert "Limitation 3" not in slides


def test_optional_citation_mismatches_follow_heldout_metrics(metrics):
    errors = metrics["error_analysis"]
    false_positive = errors["false_positives"].pop()
    false_negative = errors["false_negatives"].pop()
    assert "Untuned Citation Completeness" not in render_report_html(metrics)
    assert "Untuned rule-6 citations" not in render_slides_html(metrics)

    metrics["citation_mismatches"] = [{
        "claim_id": "CLM-TEST-CIT", "expected_citations": ["C-03", "C-04"],
        "predicted_citations": ["ev-form-description", "ev-pdf-estimate-zones"],
        "note": "Missing clauses <C-03 & C-04>",
    }]
    heldout = metrics["splits"]["heldout"]
    report = render_report_html(metrics)
    for token in ("Untuned Citation Completeness", "CLM-TEST-CIT", "C-03, C-04",
                  "ev-form-description, ev-pdf-estimate-zones", "Missing clauses &lt;C-03 &amp; C-04&gt;"):
        assert token in report
    assert "citation exact accuracy" not in report

    heldout["citation_exact_accuracy"] = 31 / 32
    assert "31/32 = 96.88%" in render_report_html(metrics)
    slides = render_slides_html(metrics)
    referrals = slides.split("What the referrals missed or overflagged")[1].split("Synthetic scope")[0]
    assert "Untuned rule-6 citations · 1/32 held-out cases" in referrals
    assert "CLM-TEST-CIT" in referrals

    for kind, case in (("false_positives", false_positive), ("false_negatives", false_negative)):
        errors[kind].append(case)
        assert "Untuned rule-6 citations" not in render_slides_html(metrics)
        errors[kind].clear()

    metrics["citation_mismatches"].clear()
    assert "Untuned Citation Completeness" not in render_report_html(metrics)
    assert "Untuned rule-6 citations" not in render_slides_html(metrics)


def test_build_pdfs_geometry_content_and_metadata(tmp_path, metrics_path, metrics):
    report, slides = build_pdfs(metrics_path, tmp_path / "out")
    assert report.name == "VeriClaim_Report.pdf"
    assert slides.name == "VeriClaim_Slides.pdf"
    with pymupdf.open(report) as pdf:
        assert len(pdf) >= 2
        assert all(page.rect == pymupdf.paper_rect("a4") for page in pdf)
        assert pdf.metadata["creationDate"] == pdf.metadata["modDate"] == ""
        for i, page in enumerate(pdf, 1):
            assert f"Page {i} of {len(pdf)}" in page.get_text()
        text_flags = pymupdf.TEXTFLAGS_TEXT & ~pymupdf.TEXT_PRESERVE_LIGATURES
        extracted = " ".join(" ".join(page.get_text(flags=text_flags).split()) for page in pdf)
        for token in ("Executive Summary", "Architecture & Blind Boundary", "Frozen Held-Out Provenance",
                      "Threshold Sweep", "Operational Profile", "93.75%", "84.38%", "163.62",
                      "62.5%", "€0.00", "0.60", "CLM-TEST-FP", "CLM-TEST-FN"):
            assert token in extracted
        for key in ("git_commit", "heldout_commit", "heldout_manifest_sha256"):
            assert metrics["metadata"][key] in extracted

    with pymupdf.open(slides) as pdf:
        assert len(pdf) == 2
        assert all(page.rect == pymupdf.Rect(0, 0, 960, 540) for page in pdf)
        assert pdf.metadata["creationDate"] == pdf.metadata["modDate"] == ""
        numbers, limitations = (" ".join(page.get_text().split()) for page in pdf)
        for token in ("Evaluation Numbers & Multimodal Ablation", "93.75%", "84.38%", "+6.25 pp",
                      "4/5 ablation-sensitive cases", "2/5 without images", "Precision 75%",
                      "Recall 60%", "0%", "Page 1 of 2"):
            assert token in numbers
        for token in ("Honest Limits, Cost/Latency & Defense Readiness", "19.38 ms", "163.62 ms",
                      "€0.00", "CLM-TEST-FP", "CLM-TEST-FN", "Glare on wet panels", "Page 2 of 2"):
            assert token in limitations


def test_png_charts_are_embedded_and_missing_charts_are_optional(tmp_path, metrics_path, metrics):
    charts = tmp_path / "charts"
    charts.mkdir()
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 360, 180), False)
    pixmap.clear_with(150)
    pixmap.save(charts / "ablation.png")
    (charts / "broken.png").write_bytes(b"\x89PNG\r\n\x1a\ninvalid data")
    chart_map = {
        "image_ablation": "ablation.png",
        "threshold_sweep": "missing.png",
        "latency_breakdown": "broken.png",
    }
    metrics["charts"] = chart_map
    metrics_path.write_text(json.dumps(metrics), encoding="utf-8")

    report, slides = build_pdfs(metrics_path, tmp_path / "present", charts_dir=charts)
    assert 'src="data:image/png;base64,' in render_report_html(metrics, charts_dir=charts)
    assert "<figcaption>Image ablation</figcaption>" in render_report_html(metrics, charts_dir=charts)
    assert "<figcaption>" not in render_slides_html(metrics, charts_dir=charts)
    with pymupdf.open(report) as pdf:
        assert sum(len(page.get_images()) for page in pdf) == 1
        assert any("Optional charts unavailable" in page.get_text() for page in pdf)
    with pymupdf.open(slides) as pdf:
        assert len(pdf) == 2
        assert len(pdf[0].get_images()) == 1

    report, _ = build_pdfs(metrics_path, tmp_path / "absent")
    with pymupdf.open(report) as pdf:
        assert not any(page.get_images() for page in pdf)
        assert any("Optional charts unavailable" in page.get_text() for page in pdf)


def test_chart_paths_cannot_escape_local_chart_directory(tmp_path, metrics):
    charts = tmp_path / "charts"
    charts.mkdir()
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 16, 16), False)
    pixmap.clear_with(150)
    pixmap.save(tmp_path / "outside.png")
    metrics["charts"] = {"image_ablation": "../outside.png"}
    assert "data:image/png" not in render_report_html(metrics, charts_dir=charts)


def test_build_is_byte_identical(tmp_path, metrics_path):
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 180, 90), False)
    pixmap.clear_with(120)
    pixmap.save(tmp_path / "image_ablation.png")
    first = build_pdfs(metrics_path, tmp_path / "one", write_html=True)
    second = build_pdfs(metrics_path, tmp_path / "two", write_html=True)
    for one, two in zip(first, second, strict=True):
        assert one.read_bytes() == two.read_bytes()
        assert one.with_suffix(".html").read_bytes() == two.with_suffix(".html").read_bytes()


def test_repository_pdfs_match_evaluation_outputs(tmp_path):
    project = Path(__file__).resolve().parents[1]
    metrics_path = project / "results" / "metrics.json"
    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    meta = metrics["metadata"]
    manifest = project / "data" / "heldout" / "MANIFEST.sha256"
    assert meta["heldout_manifest_sha256"] == sha256(manifest.read_bytes()).hexdigest()
    assert set(metrics["charts"]) == {"confusion_matrix", "threshold_sweep", "image_ablation", "latency_breakdown"}
    assert all((metrics_path.parent / path).is_file() for path in metrics["charts"].values())
    fresh_report, fresh_slides = build_pdfs(metrics_path, tmp_path)

    def snapshot(pdf):
        # Compare visible content without depending on PDF object encoding.
        flags = pymupdf.TEXTFLAGS_TEXT & ~pymupdf.TEXT_PRESERVE_LIGATURES
        return [(
            " ".join(page.get_text(flags=flags).split()),
            [image["digest"] for image in page.get_image_info(hashes=True)],
        ) for page in pdf]

    with pymupdf.open(project / "report" / fresh_report.name) as report, pymupdf.open(fresh_report) as fresh:
        assert report.is_pdf and not report.is_repaired
        pages = snapshot(report)
        assert pages == snapshot(fresh)
        assert len({digest for _, images in pages for digest in images}) == 4
        text = " ".join(text for text, _ in pages)
        assert meta["git_commit"] in text
        assert meta["heldout_manifest_sha256"] in text
        for mismatch in metrics["citation_mismatches"]:
            assert mismatch["claim_id"] in text

    with pymupdf.open(project / "report" / fresh_slides.name) as slides, pymupdf.open(fresh_slides) as fresh:
        assert slides.is_pdf and not slides.is_repaired
        assert len(slides) == 2
        assert all(page.rect == pymupdf.Rect(0, 0, 960, 540) for page in slides)
        assert snapshot(slides) == snapshot(fresh)
        chart, = slides[0].get_image_info()
        bounds = pymupdf.Rect(chart["bbox"])
        assert (bounds.x0 + bounds.x1) / 2 == pytest.approx(slides[0].rect.width / 2, abs=1)
        assert bounds.height >= 145
        citation_line = next(line for line in slides[1].get_text().splitlines() if "Untuned rule-6 citations" in line)
        assert all(case["claim_id"] in citation_line for case in metrics["citation_mismatches"])
        assert "avoid leakage." in citation_line


def test_cli_writes_both_pdfs_and_htmls(tmp_path, metrics_path):
    project = Path(__file__).resolve().parents[1]
    out = tmp_path / "cli"
    result = subprocess.run(
        [sys.executable, "scripts/build_report.py", "--metrics", str(metrics_path),
         "--output-dir", str(out), "--write-html"],
        cwd=project, capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
    assert {path.name for path in out.iterdir()} == {
        "VeriClaim_Report.pdf", "VeriClaim_Report.html", "VeriClaim_Slides.pdf", "VeriClaim_Slides.html",
    }
    assert (out / "VeriClaim_Report.html").read_text(encoding="utf-8").startswith("<!doctype html>")
