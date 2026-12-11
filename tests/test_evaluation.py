"""Tests for the evaluation harness and metrics."""

import pytest

from vericlaim.config import Settings
from vericlaim.contracts.decision import ClaimDecision, DecisionKind, Route
from vericlaim.evaluation.harness import (
    CaseOutcome,
    load_synthetic_cases,
    run_perturbations,
    run_synthetic_suite,
)
from vericlaim.evaluation.metrics import (
    decision_metrics,
    extraction_metrics,
    fraud_metrics,
    ops_metrics,
)
from vericlaim.ingest.policy import PolicyBook
from vericlaim.pipeline import Pipeline
from vericlaim.reasoning.clauses import load_clause_registry


@pytest.fixture(scope="module")
def pipeline(tmp_path_factory, synthetic_dir):
    var_dir = tmp_path_factory.mktemp("eval-var")
    registry = load_clause_registry(
        synthetic_dir / "contracts" / "auto-policy-synthetic.md"
    )
    book = PolicyBook.from_json(synthetic_dir / "policies.json")
    return Pipeline(registry, book, Settings(var_dir=var_dir))


@pytest.fixture(scope="module")
def outcomes(pipeline, synthetic_dir):
    return run_synthetic_suite(pipeline, synthetic_dir)


def _fake_outcome(
    matches: bool = True,
    route: Route = Route.AUTOMATIC,
    expected_route: str = "automatic",
    fraud_risk: str = "low",
    score: float = 0.05,
    citation_ok: bool = True,
) -> CaseOutcome:
    decision = ClaimDecision(
        claim_id="CLM-TEST",
        decision=DecisionKind.COVERED,
        route=route,
        fraud_score=score,
        citations=[],
        confidence=0.9,
        explanation="decision de test",
    )
    return CaseOutcome(
        case_id="CLM-TEST",
        decision=decision,
        expected_route=expected_route,
        expected_fraud_risk=fraud_risk,
        matches=matches,
        citation_existence_ok=citation_ok,
        estimate_fields={"amount_eur": "1850", "date": "2026-11-18"},
    )


def test_synthetic_suite_matches_expected(outcomes):
    assert [outcome.case_id for outcome in outcomes] == [
        "CLM-SYN-001",
        "CLM-SYN-002",
        "CLM-SYN-003",
        "CLM-SYN-004",
    ]
    assert all(outcome.matches for outcome in outcomes)
    assert all(outcome.citation_existence_ok for outcome in outcomes)


def test_decision_metrics(outcomes):
    metrics = decision_metrics(outcomes)

    assert metrics["decision_accuracy"] == 1.0
    assert metrics["automatic_precision"] == 1.0
    assert metrics["review_recall"] == 1.0
    assert metrics["abstention_rate"] == 0.5
    assert metrics["invalid_citation_decisions"] == 0
    assert metrics["citation_existence_rate"] == 1.0


def test_fraud_metrics(outcomes):
    metrics = fraud_metrics(outcomes)

    assert metrics["tp"] == 1
    assert metrics["tn"] == 2
    assert metrics["fp"] == 0
    assert metrics["fn"] == 0
    assert metrics["excluded"] == 1
    assert metrics["precision"] == 1.0
    assert metrics["recall"] == 1.0
    assert metrics["f1"] == 1.0
    assert max(metrics["scores"]) > metrics["threshold"]


def test_extraction_metrics(outcomes):
    metrics = extraction_metrics(outcomes)

    assert metrics["amount_eur"]["accuracy"] == 1.0
    assert metrics["date"]["accuracy"] == 1.0
    assert metrics["amount_eur"]["total"] == 3


def test_ops_metrics(outcomes):
    metrics = ops_metrics(outcomes)

    assert metrics["runs"] == 4
    assert metrics["latency_mean_ms"] >= 0.0
    assert metrics["latency_p95_ms"] >= metrics["latency_mean_ms"]
    assert metrics["estimated_cost_eur"] == 0.0


def test_perturbations_pass(pipeline, sample_claim_dir, synthetic_dir, tmp_path):
    pytest.importorskip("rapidocr_onnxruntime")
    results = run_perturbations(
        pipeline, sample_claim_dir, synthetic_dir, tmp_path
    )

    assert [result.name for result in results] == [
        "missing_repair_estimate",
        "incident_outside_policy_window",
        "corrupt_image",
        "declared_amount_tampered",
        "malformed_model_output",
        "model_unavailable",
        "scanned_estimate",
        "prompt_injection",
        "out_of_domain_claim",
    ]
    assert all(result.passed for result in results), [
        (result.name, result.decision.decision.value, result.decision.route.value)
        for result in results
        if not result.passed
    ]


def test_apply_perturbation_changes_the_folder(synthetic_dir):
    from vericlaim.evaluation.harness import apply_perturbation, load_synthetic_cases

    base = next(
        case
        for case in load_synthetic_cases(synthetic_dir)
        if case.form.claim_id == "CLM-SYN-001"
    )

    stripped = apply_perturbation(base, "missing_estimate")
    tampered = apply_perturbation(base, "amount_tampered")
    moved = apply_perturbation(base, "date_outside_window")

    assert all(
        "repair-estimate" not in attachment.relative_path
        for attachment in stripped.attachments
    )
    assert tampered.form.amount_eur == 9800
    assert moved.form.incident.date.isoformat() == "2027-02-15"
    assert base.form.amount_eur == 1850

    with pytest.raises(ValueError):
        apply_perturbation(base, "unknown")


def test_metrics_empty_defaults():
    assert decision_metrics([])["decision_accuracy"] == 0.0
    assert fraud_metrics([])["excluded"] == 0
    assert extraction_metrics([])["amount_eur"]["accuracy"] == 0.0
    assert ops_metrics([])["runs"] == 0


def test_decision_metrics_penalize_wrong_route_and_citations():
    outcomes = [
        _fake_outcome(matches=False, citation_ok=False),
        _fake_outcome(),
    ]

    metrics = decision_metrics(outcomes)

    assert metrics["decision_accuracy"] == 0.5
    assert metrics["invalid_citation_decisions"] == 1
    assert metrics["citation_existence_rate"] == 0.5


def test_unsafe_automatic_payment_is_counted():
    outcomes = [
        _fake_outcome(
            matches=False,
            route=Route.AUTOMATIC,
            expected_route="human_review",
        )
    ]

    metrics = decision_metrics(outcomes)

    assert metrics["unsafe_automatic_payments"] == 1


def test_fraud_metrics_exclude_unknown_labels():
    outcomes = [
        _fake_outcome(fraud_risk="unknown", score=0.7),
        _fake_outcome(fraud_risk="high", score=0.7),
    ]

    metrics = fraud_metrics(outcomes)

    assert metrics["excluded"] == 1
    assert metrics["tp"] == 1
