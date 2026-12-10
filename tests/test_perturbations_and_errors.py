"""Tests covering all 8 systematic perturbations and error-state resilience."""

from __future__ import annotations

from vericlaim.config import Settings
from vericlaim.eval.perturbations import run_perturbation_suite


async def test_all_eight_perturbations_pass() -> None:
    settings = Settings.from_env()
    results = await run_perturbation_suite(settings)
    assert len(results) == 8
    for row in results:
        assert row["passed"], f"Perturbation failed: {row}"
        assert row["citations_valid"], f"Invalid citations produced under perturbation: {row}"
