"""A claims handler confirms or overrides the system's decision, always with a reason, and it goes in the history.

Uses the vericlaim_test database; skipped when Postgres is not reachable.
"""

from __future__ import annotations

import pytest

from conftest import needs_postgres, staff_headers
from vericlaim.db import new_session
from vericlaim.orchestrator import decide_claim

pytestmark = needs_postgres

CLAIM = "CLM-SYN-001"
REASON = "Photos and estimate match the declared collision."


@pytest.fixture()
def decided(loaded):
    """The loaded dataset, with a system decision for CLM-SYN-001."""
    with new_session() as session:
        record = decide_claim(session, CLAIM)
        session.commit()
    return loaded, record



def test_a_handler_confirms_with_a_reason_and_it_is_in_the_history(loaded):
    """CLM-SYN-004 is decided by the system (not covered): the handler confirms it."""
    with new_session() as session:
        record = decide_claim(session, "CLM-SYN-004")
        session.commit()
    assert record.decision == "not_covered"
    handler = staff_headers(loaded, "handler")
    body = {"action": "confirm", "reason": REASON}
    answer = loaded.post("/admin/claims/CLM-SYN-004/review", headers=handler, json=body)
    assert answer.status_code == 201
    line = answer.json()[0]
    assert (line["kind"], line["actor"], line["role"]) == ("decision_confirmed", "handler", "claims_handler")
    detail = line["detail"]
    assert (detail["decision"], detail["reason"], detail["amount_eur"]) == ("not_covered", REASON, None)


def test_an_undetermined_decision_cannot_be_confirmed_only_overridden(decided):
    client, record = decided
    assert record.decision == "undetermined"
    body = {"action": "confirm", "reason": REASON}
    handler = staff_headers(client, "handler")
    assert client.post(f"/admin/claims/{CLAIM}/review", headers=handler, json=body).status_code == 422


def test_an_override_says_the_new_decision_and_the_customer_sees_it(decided):
    client, _ = decided
    handler = staff_headers(client, "handler")
    body = {"action": "override", "decision": "not_covered", "reason": "The damage is older than the declared date."}
    assert client.post(f"/admin/claims/{CLAIM}/review", headers=handler, json=body).status_code == 201
    history = client.get(f"/admin/claims/{CLAIM}/history", headers=handler).json()
    assert history[0]["kind"] == "decision_overridden"
    assert history[0]["detail"]["system_decision"] in ("covered", "not_covered", "undetermined")
    with new_session() as session:
        from vericlaim.api import _stage
        from vericlaim.db import ClaimRow

        assert _stage(session, session.get(ClaimRow, CLAIM)) == ("decided", "not_covered", None)


@pytest.mark.parametrize("body", [
    {"action": "confirm", "reason": ""},
    {"action": "confirm", "reason": "ok"},  # too short to be a reason
    {"action": "override", "reason": REASON},  # an override needs a decision
    {"action": "approve", "reason": REASON},
])
def test_a_review_without_a_real_reason_or_decision_is_refused(decided, body):
    client, _ = decided
    handler = staff_headers(client, "handler")
    assert client.post(f"/admin/claims/{CLAIM}/review", headers=handler, json=body).status_code == 422


def test_only_a_handler_or_the_admin_reviews(decided):
    client, _ = decided
    body = {"action": "override", "decision": "covered", "reason": REASON}
    analyst = client.post(f"/admin/claims/{CLAIM}/review", headers=staff_headers(client, "analyst"), json=body)
    assert analyst.status_code == 403
    assert client.post(f"/admin/claims/{CLAIM}/review", json=body).status_code == 201  # the client is the admin
    client.cookies.clear()
    assert client.post(f"/admin/claims/{CLAIM}/review", json=body).status_code == 401


def test_a_claim_without_a_decision_cannot_be_reviewed(loaded):
    body = {"action": "override", "decision": "covered", "reason": REASON}
    answer = loaded.post("/admin/claims/CLM-SYN-002/review", json=body)
    assert (answer.status_code, answer.json()["detail"]) == (409, "the system has not decided this claim yet")
