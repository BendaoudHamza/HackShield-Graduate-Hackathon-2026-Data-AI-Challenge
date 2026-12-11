"""Tests for the VeriClaim evaluation runner and generated eval report."""

from __future__ import annotations

import json
from pathlib import Path

from backend.eval_runner import main as eval_main

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_eval_runner_generates_valid_report_and_zero_uncited_rate(tmp_path: Path) -> None:
    report_path = tmp_path / "eval-report.json"
    rc = eval_main(["--offline", "--output", str(report_path)])
    assert rc == 0
    assert report_path.is_file()

    report = json.loads(report_path.read_text(encoding="utf-8"))
    required_sections = {
        "official_regression",
        "synthetic_benchmark",
        "fraud_metrics",
        "threshold_sweep",
        "operations",
        "vision_metrics",
    }
    assert required_sections.issubset(report.keys())

    official = report["official_regression"]
    assert official["n_cases"] == 4
    assert official["all_passed"] is True
    assert all(case["citation_valid"] for case in official["cases"])

    bench = report["synthetic_benchmark"]
    assert bench["is_synthetic"] is True
    assert bench["n_cases"] == 38
    assert bench["accuracy"] >= 0.90
    assert bench["uncited_decision_rate"] == 0.0
    assert bench["citation_validity_rate"] == 1.0
    assert bench["false_auto_payout_rate"] == 0.0

    metadata = report["metadata"]
    assert metadata["label_provenance"]
    assert metadata["python_version"]
    assert metadata["generated_at"]
    assert "git_dirty" in metadata

    fraud = report["fraud_metrics"]
    assert set(fraud["confusion_matrix"].keys()) == {"tp", "fp", "tn", "fn"}
    assert fraud["f1"] >= 0.95
    assert fraud["threshold"] == 0.6

    assert len(report["threshold_sweep"]) == 6
    ops = report["operations"]
    assert ops["estimated_api_cost_usd"] == 0.0
    assert ops["offline_mode_verified"] is True
    assert ops["avg_latency_ms"] >= 0.0
    assert ops["p95_latency_ms"] >= 0.0


def test_committed_results_eval_report_matches_schema() -> None:
    committed_report = REPO_ROOT / "results" / "eval-report.json"
    assert committed_report.is_file()
    data = json.loads(committed_report.read_text(encoding="utf-8"))
    assert data["official_regression"]["all_passed"] is True
    assert data["synthetic_benchmark"]["n_cases"] == 38
    assert data["synthetic_benchmark"]["uncited_decision_rate"] == 0.0
    assert data["metadata"]["label_provenance"]
