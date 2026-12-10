"""Agents fed by the REAL intake.validate_claim (not the hand-written loader in test_agents.py)."""
from __future__ import annotations

from pathlib import Path

import pytest

from vericlaim.agents import document_agent, form_agent, policy_agent
from vericlaim.intake import load_policies, load_raw_claims, validate_claim

ROOT = Path(__file__).resolve().parents[1]
SYN = ROOT / "data" / "synthetic-dataset"
SAMPLE = ROOT / "data" / "sample-claim"

# claim -> (declared, estimate amount or None, deductible, includes_type)
EXPECTED = {
    "CLM-SYN-001": (1850, 1850, 300, True),
    "CLM-SYN-002": (4200, None, 500, True),
    "CLM-SYN-003": (9800, 1850, 750, True),
    "CLM-SYN-004": (3100, 1850, 0, False),
}


def _all(claim, base):
    return {e.evidence_id: e for e in form_agent.run(claim, base) + policy_agent.run(claim, base) + document_agent.run(claim, base)}


@pytest.mark.parametrize("raw", load_raw_claims(SYN / "claims.json"), ids=lambda r: r["claim_id"])
def test_reference_cases_through_real_intake(raw):
    claim = validate_claim(raw, SYN, load_policies(SYN / "policies.json"))
    declared, estimate, deductible, includes = EXPECTED[claim.claim_id]
    ev = _all(claim, SYN)
    assert ev["ev-form-declared-amount"].attributes["declared_amount_eur"] == declared
    assert ev["ev-policy-deductible"].attributes["deductible_eur"] == deductible
    assert ev["ev-policy-coverage"].attributes["coverage_includes_incident_type"] is includes
    assert ev["ev-policy-period"].attributes["incident_in_policy_period"] is True
    if estimate is None:
        assert ev["ev-pdf-missing-estimate"].attributes["reason"] == "not_attached"
    else:
        assert ev["ev-pdf-estimate-amount"].attributes["amount_eur"] == estimate
        assert ev["ev-pdf-estimate-date"].attributes["estimate_date"] == "2026-11-18"


def test_sample_claim_through_real_intake():
    claim = validate_claim(load_raw_claims(SAMPLE / "claim.json")[0], SAMPLE, load_policies(SYN / "policies.json"))
    ev = _all(claim, SAMPLE)
    assert ev["ev-form-incident-type"].attributes["incident_type"] == "collision"  # inferred by intake
    assert ev["ev-policy-period"].attributes["incident_in_policy_period"] is None  # sample has no period
    assert ev["ev-pdf-estimate-amount"].attributes["amount_eur"] == 1850