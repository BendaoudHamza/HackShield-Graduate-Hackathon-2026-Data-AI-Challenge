import json

import pytest
from pydantic import ValidationError

from vericlaim.config import DATA_DIR, get_settings
from vericlaim.models import (
    Claim,
    ConsistencyIssue,
    ConsistencyResult,
    ConsistencyStatus,
    CoverageResult,
    Decision,
    ErrorState,
    Evidence,
    FraudResult,
    FraudRisk,
    FraudSignal,
    Policy,
)

SYNTHETIC = DATA_DIR / "synthetic-dataset"
SAMPLE = DATA_DIR / "sample-claim"


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


# --- Claim and policy ---------------------------------------------------------


@pytest.mark.parametrize("raw", load(SYNTHETIC / "claims.json"), ids=lambda r: r["claim_id"])
def test_synthetic_claims_parse(raw):
    claim = Claim.model_validate(raw)
    assert claim.policy_id == raw["policy_id"]
    assert claim.estimated_amount_eur == raw["estimated_amount_eur"]
    assert claim.incident.type == raw["incident"]["type"]
    assert [a.path for a in claim.attachments] == raw["attachments"]


def test_sample_claim_layout_is_normalised():
    claim = Claim.model_validate(load(SAMPLE / "claim.json"))
    assert claim.policy_id == "POL-SYN-001"
    assert claim.estimated_amount_eur == 1850
    assert claim.incident.location == "Parking public - zone A"
    assert claim.incident.type is None
    assert claim.policy.coverage == ["dommages collision"]
    assert claim.policy.deductible_eur == 300
    assert claim.attachments[3].path == "repair-estimate.txt"
    assert claim.attachments[3].declared_type == "pdf"


@pytest.mark.parametrize(
    "mutate",
    [
        lambda c: c.pop("claim_id"),
        lambda c: c.update(estimated_amount_eur=0),
        lambda c: c["incident"].update(date="17/11/2026"),
        lambda c: c.update(unexpected_field=1),
    ],
    ids=["missing-id", "zero-amount", "bad-date", "unknown-field"],
)
def test_invalid_claim_rejected(mutate):
    raw = load(SYNTHETIC / "claims.json")[0]
    mutate(raw)
    with pytest.raises(ValidationError):
        Claim.model_validate(raw)


@pytest.mark.parametrize("raw", load(SYNTHETIC / "policies.json"), ids=lambda r: r["policy_id"])
def test_policies_parse(raw):
    policy = Policy.model_validate(raw)
    assert policy.effective_from <= policy.effective_to


# --- Reasoning contracts ------------------------------------------------------


def test_fraud_result_projects_onto_store_block():
    result = FraudResult(
        score=0.35,
        risk=FraudRisk.MEDIUM,
        signals=[
            FraudSignal(
                name="estimate_before_incident",
                description="Repair estimate dated before the incident.",
                weight=0.35,
                evidence_ids=["ev-pdf-estimate-date", "ev-form-incident-date"],
            )
        ],
    )
    block = result.to_store()
    assert block.score == 0.35
    assert "ev-pdf-estimate-date" in block.signals[0]


def test_unknown_fraud_risk_is_representable():
    assert FraudResult(score=0.0, risk="unknown").risk is FraudRisk.UNKNOWN


def test_consistency_status_must_match_issues():
    with pytest.raises(ValidationError):
        ConsistencyResult(status=ConsistencyStatus.INCONSISTENT, issues=[])
    issue = ConsistencyIssue(description="x", evidence_ids=["ev-a"], severity="minor")
    with pytest.raises(ValidationError):
        ConsistencyResult(status=ConsistencyStatus.CONSISTENT, issues=[issue])


def test_coverage_result_rejects_bad_clause_id():
    CoverageResult(policy_found=True, applicable_clauses=["C-01", "C-05"])
    with pytest.raises(ValidationError):
        CoverageResult(policy_found=True, applicable_clauses=["clause-1"])


def test_error_states_match_architecture_md():
    assert {s.value for s in ErrorState} == {
        "invalid_input",
        "low_quality",
        "extraction_failed",
        "citation_invalid",
        "needs_human_review",
    }


COVERED = dict(
    claim_id="CLM-SYN-001",
    decision="covered",
    outcome="covered",
    route="automatic",
    fraud_score=0.0,
    fraud_risk="low",
    eligible_amount_eur=1550,
    citations=["ev-form-incident-date", "ev-pdf-estimate-amount", "C-01", "C-05"],
    confidence=0.93,
    needs_human_review=False,
    explanation="Collision covered under C-01; 1850 EUR minus the 300 EUR deductible (C-05).",
)


def test_decision_contains_results_expectations_fields():
    dumped = Decision(**COVERED).model_dump(mode="json")
    required = {"claim_id", "decision", "route", "fraud_score", "fraud_signals",
                "eligible_amount_eur", "citations", "confidence", "needs_human_review", "explanation"}
    assert required <= dumped.keys()


def test_fraud_review_decision_is_valid():
    Decision(**{**COVERED, "decision": "undetermined", "outcome": "human_review", "route": "fraud_review",
                "fraud_score": 0.85, "fraud_risk": "high", "eligible_amount_eur": None,
                "citations": ["C-01", "C-04"], "needs_human_review": True, "review_reason": "fraud_signals"})


@pytest.mark.parametrize(
    "override",
    [
        {"route": "human_review"},  # needs_human_review still false
        {"decision": "undetermined", "outcome": "covered"},  # undetermined left on automatic route
        {"outcome": "not_covered"},  # outcome disagrees with decision
        {"citations": ["ev-Bad ID"]},
        {"citations": []},
        {"decision": "not_covered", "outcome": "not_covered"},  # amount on a refusal
        {"confidence": 1.2},
    ],
)
def test_incoherent_decision_rejected(override):
    with pytest.raises(ValidationError):
        Decision(**{**COVERED, **override})


def test_evidence_status_lives_in_attributes():
    ev = Evidence(evidence_id="ev-form-missing-repair-estimate", source_type="form",
                  claim="No repair estimate was provided.", confidence=1.0,
                  attributes={"status": "missing", "missing": "repair_estimate"})
    assert ev.status == "missing"
    with pytest.raises(ValidationError):
        Evidence(evidence_id="ev-x", source_type="form", claim="x", confidence=1, attributes={"status": "bogus"})


def test_settings_work_without_api_key(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.setattr("vericlaim.config.load_dotenv", lambda *a, **k: None)
    assert get_settings().offline is True
