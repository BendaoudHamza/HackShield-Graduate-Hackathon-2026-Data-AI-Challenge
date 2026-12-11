import asyncio
import json
from pathlib import Path

import pytest

from eval.run_eval import compute_metrics
from vericlaim.orchestrator import process_claim

DATA = Path(__file__).resolve().parents[1] / "data" / "synthetic-dataset"


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("VERICLAIM_MOCK", "1")


def load_case(number):
    claims = json.loads((DATA / "claims.json").read_text())
    policies = json.loads((DATA / "policies.json").read_text())
    claim = next(c for c in claims if c["claim_id"] == f"CLM-SYN-{number:03}")
    policy = next(p for p in policies if p["policy_id"] == claim["policy_id"])
    return claim, policy


@pytest.mark.parametrize("number,risk,score,route", [
    (1, "low", 0.05, "automatic"),
    (2, "unknown", None, "human_review"),
    (3, "high", 0.85, "fraud_review"),
    (4, "low", 0.05, "automatic"),
])
def test_public_risk_and_route(number, risk, score, route):
    result = asyncio.run(process_claim(*load_case(number), DATA))
    decision = result.decision
    assert decision.fraud_score == score
    assert decision.fraud_risk == risk
    assert decision.route == route
    fraud = result.evidence_store["fraud"]
    assert fraud["risk"] == risk
    assert 0 <= fraud["score"] <= 1
    if number == 4:
        assert not decision.fraud_signals
        assert "repair-estimate.txt" in fraud["notes"][0]
        assert any(e["source_type"] == "pdf" for e in result.evidence_store["evidences"])


def test_missing_estimate_does_not_erase_an_independent_signal():
    claim, policy = load_case(2)
    claim["incident"]["date"] = "2025-12-01"
    decision = asyncio.run(process_claim(claim, policy, DATA)).decision
    assert decision.route == "fraud_review"
    assert decision.fraud_score == 0.62
    assert "ev-policy-period" in decision.citations


def test_relevant_mechanical_estimate_still_counts(tmp_path):
    claim, policy = load_case(4)
    claim["claim_id"] = "another-engine-claim"
    claim["attachments"] = ["engine.txt"]
    (tmp_path / "engine.txt").write_text(
        "Zone: moteur et transmission\nMontant total TTC: 1850 EUR\nDate du devis: 2026-11-18\n"
    )
    result = asyncio.run(process_claim(claim, policy, tmp_path))
    assert result.decision.fraud_score == 0.85
    assert len(result.decision.fraud_signals) == 2


def test_unscored_claim_is_counted_without_treating_it_as_low_risk():
    result = asyncio.run(process_claim(*load_case(2), DATA))
    record = dict(claim_id=result.decision.claim_id, ok=True, status=result.status, latency_ms=1,
                  evidence_ids=[], cost_eur=0, decision=result.decision.model_dump())
    expected = json.loads((DATA / "expected-results.json").read_text())[1]
    expected["fraud_label"] = False  # Simulate a known outcome discovered after the review.
    metrics = compute_metrics([record], [expected], 0.5, {"C-03"})["fraud"]
    assert metrics["risk_accuracy"] == 1
    assert metrics["n_unscored_labelled"] == 1
    assert metrics["confusion"]["tn"] == 0
