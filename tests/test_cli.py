"""CLI commands, run in-process against tmp output directories."""

import json
from pathlib import Path

from typer.testing import CliRunner

from vericlaim.cli import app
from vericlaim.config import SAMPLE_CLAIM, SYNTHETIC_CLAIMS

runner = CliRunner()


def test_run_single_claim(tmp_path: Path) -> None:
    res = runner.invoke(app, ["run", "--claim", str(SAMPLE_CLAIM), "--out", str(tmp_path)])
    assert res.exit_code == 0, res.output
    assert "CLM-DEMO-001" in res.output
    assert (tmp_path / "CLM-DEMO-001" / "decision.json").is_file()


def test_run_dataset_claim(tmp_path: Path) -> None:
    args = ["run", "--dataset", str(SYNTHETIC_CLAIMS), "--claim-id", "CLM-SYN-004", "--out", str(tmp_path)]
    res = runner.invoke(app, args)
    assert res.exit_code == 0, res.output
    assert "not_covered" in res.output


def test_run_rejects_ambiguous_arguments(tmp_path: Path) -> None:
    assert runner.invoke(app, ["run", "--out", str(tmp_path)]).exit_code != 0
    assert runner.invoke(app, ["run", "--dataset", str(SYNTHETIC_CLAIMS)]).exit_code != 0


def test_run_all_writes_summary_and_example(tmp_path: Path) -> None:
    res = runner.invoke(app, ["run-all", "--out", str(tmp_path)])
    assert res.exit_code == 0, res.output
    assert "4/4 cases match" in res.output
    summary = json.loads((tmp_path / "synthetic_results.json").read_text(encoding="utf-8"))
    assert summary["passed"] == 4
    example = json.loads((tmp_path / "example-decision.json").read_text(encoding="utf-8"))
    assert example["claim_id"] == "CLM-SYN-001" and example["eligible_amount_eur"] == 1550


def test_run_all_reports_mismatch(tmp_path: Path) -> None:
    expected = [
        {
            "claim_id": "CLM-SYN-001",
            "coverage_decision": "not_covered",
            "route": "automatic",
            "fraud_risk": "low",
            "required_citations": ["C-01"],
        }
    ]
    exp_file = tmp_path / "expected.json"
    exp_file.write_text(json.dumps(expected), encoding="utf-8")
    res = runner.invoke(app, ["run-all", "--expected", str(exp_file), "--out", str(tmp_path / "o")])
    assert res.exit_code == 1
    assert "MISMATCH" in res.output


def test_run_exits_non_zero_when_outputs_cannot_be_written(tmp_path: Path) -> None:
    """A file where the output folder should be: the decision is printed, the exit code says it failed."""
    blocker = tmp_path / "out"
    blocker.write_text("not a folder", encoding="utf-8")
    res = CliRunner().invoke(
        app, ["run", "--dataset", str(SYNTHETIC_CLAIMS), "--claim-id", "CLM-SYN-001", "--out", str(blocker)]
    )
    assert res.exit_code == 2
    assert "outputs not written" in res.output
