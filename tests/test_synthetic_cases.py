"""Step 1 acceptance: the 4 official synthetic cases (expected: 4 passed)."""
import pytest

from vericlaim.pipeline import process_claim

CASES = ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"]


@pytest.mark.parametrize("cid", CASES)
def test_official_case(cid, env, expected):
    d, store = process_claim(env["claims"][cid], env["policies"], env["clauses"], env["ds"])
    exp = expected[cid]
    assert d.decision == exp["coverage_decision"]
    assert d.route == exp["route"]
    assert d.fraud_level == exp["fraud_risk"]
    assert set(exp["required_citations"]) <= set(d.citations)
    # traceability: every citation exists
    valid = store.ids() | env["clauses"].ids
    assert all(c in valid for c in d.citations)


def test_case1_deductible_applied(env):
    d, _ = process_claim(env["claims"]["CLM-SYN-001"], env["policies"], env["clauses"], env["ds"])
    assert d.eligible_amount_eur == 1550 and not d.needs_human_review


def test_case3_no_accusation(env):
    d, _ = process_claim(env["claims"]["CLM-SYN-003"], env["policies"], env["clauses"], env["ds"])
    assert d.decision == "undetermined" and d.needs_human_review
    assert "pas une preuve de fraude" in d.explanation
