"""Tests for the generated held-out benchmark."""

from pathlib import Path

import pytest

from vericlaim.config import Settings
from vericlaim.evaluation.benchmark import build_benchmark, run_benchmark
from vericlaim.ingest.policy import PolicyBook
from vericlaim.pipeline import Pipeline
from vericlaim.reasoning.clauses import load_clause_registry


@pytest.fixture()
def pipeline(tmp_path, synthetic_dir):
    registry = load_clause_registry(
        synthetic_dir / "contracts" / "auto-policy-synthetic.md"
    )
    book = PolicyBook.from_json(synthetic_dir / "policies.json")
    return Pipeline(registry, book, Settings(var_dir=tmp_path / "var"))


def test_benchmark_builds_eight_scenarios(tmp_path, synthetic_dir):
    cases = build_benchmark(synthetic_dir, tmp_path, repeats=1)

    assert len(cases) == 8
    assert {case.expected_route for case in cases} == {
        "automatic",
        "human_review",
        "fraud_review",
    }
    names = {case.name.rsplit("-", 1)[0] for case in cases}
    assert "missing_damage_photo" in names
    assert "amount_tampered" in names


def test_benchmark_matches_expected(pipeline, tmp_path, synthetic_dir):
    pytest.importorskip("rapidocr_onnxruntime")
    cases = build_benchmark(synthetic_dir, tmp_path, repeats=1)

    outcomes = run_benchmark(pipeline, cases)

    assert all(outcome.matches for outcome in outcomes), [
        (case.name, outcome.decision.decision.value, outcome.decision.route.value)
        for case, outcome in zip(cases, outcomes)
        if not outcome.matches
    ]
