"""A person acts on the arbiter's decision (reviews.py): the claims handler confirms or overrides, the fraud analyst
clears or confirms a suspicion, in that order, and never the other way round. Skipped without Postgres.
"""

from __future__ import annotations

import pytest

from conftest import needs_postgres, staff_headers

pytestmark = needs_postgres

# The demo accounts: a review takes its role and its signature from the signed-in session.
HANDLER, ANALYST, ADMIN = "handler", "analyst", "admin"


def as_staff(client, who: str | dict) -> dict:
    """The headers of a request made by a demo account (or the headers given as they are)."""
    return staff_headers(client, who) if isinstance(who, str) else who


@pytest.fixture()
def decided(loaded, fakes):
    """The 4 dataset claims, run and decided: 001 covered and 004 not covered (automatic), 002 human review,
    003 fraud review.
    """
    from vericlaim.admin_api import run_agents_on_every_claim

    run_agents_on_every_claim()
    return loaded


def decision(client, claim_id: str) -> dict:
    return client.get(f"/admin/claims/{claim_id}/decision").json()  # the test client is signed in as the admin


def review(client, claim_id: str, who: str | dict, action: str, **fields):
    body = {"decision_id": decision(client, claim_id)["decision_id"], "action": action, "reason": "checked", **fields}
    return client.post(f"/admin/claims/{claim_id}/reviews", json=body, headers=as_staff(client, who))


def queue(client) -> dict[str, str | None]:
    return {row["claim_id"]: row["decision"]["waiting_for"] for row in client.get("/admin/claims").json()}


def test_who_has_to_act_on_each_claim(decided):
    assert queue(decided) == {"CLM-SYN-001": None, "CLM-SYN-002": "claims_handler", "CLM-SYN-003": "fraud_analyst",
                              "CLM-SYN-004": None}


def test_the_handler_settles_a_human_review_claim(decided):
    """An undetermined proposal cannot be confirmed; it is overridden, then the decision is settled."""
    answer = review(decided, "CLM-SYN-002", HANDLER, "confirm")
    assert (answer.status_code, answer.json()["detail"]) == (
        409, "an undetermined decision cannot be confirmed: override it with covered or not covered")
    answer = review(decided, "CLM-SYN-002", HANDLER, "override", decision="covered", eligible_amount_eur=900)
    assert answer.status_code == 201
    assert {k: answer.json()[k] for k in ("role", "reviewer", "action", "decision", "eligible_amount_eur")} == {
        "role": "claims_handler", "reviewer": "Claire Martin", "action": "override", "decision": "covered",
        "eligible_amount_eur": 900.0}
    body = decision(decided, "CLM-SYN-002")
    assert body["waiting_for"] is None and [r["action"] for r in body["reviews"]] == ["override"]
    assert body["record"]["decision"] == "undetermined"  # the arbiter's record is kept as it was made
    row = next(r for r in decided.get("/admin/claims").json() if r["claim_id"] == "CLM-SYN-002")
    assert row["decision"]["review"]["decision"] == "covered"
    answer = review(decided, "CLM-SYN-002", HANDLER, "override", decision="not_covered")
    assert (answer.status_code, answer.json()["detail"]) == (409, "this decision has already been settled")


def test_a_fraud_review_claim_goes_to_the_analyst_first(decided):
    answer = review(decided, "CLM-SYN-003", HANDLER, "override", decision="covered", eligible_amount_eur=100)
    assert (answer.status_code, answer.json()["detail"]) == (409, "the fraud analyst has to clear the suspicion first")
    assert review(decided, "CLM-SYN-003", ANALYST, "clear_suspicion").status_code == 201
    assert decision(decided, "CLM-SYN-003")["waiting_for"] == "claims_handler"
    answer = review(decided, "CLM-SYN-003", ANALYST, "confirm_suspicion")
    assert (answer.status_code, answer.json()["detail"]) == (
        409, "there is no suspicion to clear or confirm on this decision")
    assert review(decided, "CLM-SYN-003", HANDLER, "override", decision="not_covered").status_code == 201
    assert decision(decided, "CLM-SYN-003")["waiting_for"] is None


def test_a_confirmed_suspicion_settles_the_claim_without_a_decision(decided):
    answer = review(decided, "CLM-SYN-003", ANALYST, "confirm_suspicion")
    assert answer.status_code == 201 and answer.json()["decision"] is None
    assert decision(decided, "CLM-SYN-003")["waiting_for"] is None


@pytest.mark.parametrize(("headers", "action", "fields", "detail"), [
    (ANALYST, "override", {"decision": "covered", "eligible_amount_eur": 1}, "only the Claims handler can confirm"),
    (ANALYST, "confirm", {}, "only the Claims handler can confirm"),
    (HANDLER, "clear_suspicion", {}, "only the Fraud analyst can clear"),
    (ADMIN, "override", {"decision": "not_covered"}, "only the Claims handler can confirm"),
])
def test_each_action_belongs_to_one_role(decided, headers, action, fields, detail):
    """The fraud analyst never approves a payment; the admin does not review."""
    answer = review(decided, "CLM-SYN-003", headers, action, **fields)
    assert answer.status_code == 403 and answer.json()["detail"].startswith(detail)


@pytest.mark.parametrize("fields", [
    {"action": "override"},
    {"action": "override", "decision": "covered"},
    {"action": "override", "decision": "not_covered", "eligible_amount_eur": 10},
    {"action": "confirm", "decision": "covered"},
    {"action": "override", "decision": "not_covered", "reason": "   "},
    {"action": "override", "decision": "covered", "eligible_amount_eur": -1},
])
def test_a_review_that_does_not_make_sense_is_refused(decided, fields):
    assert review(decided, "CLM-SYN-002", HANDLER, **fields).status_code == 422


def test_a_review_is_signed_by_the_signed_in_person(decided):
    """The role and the name come from the session: role or name headers sent by the browser change nothing."""
    forged = {**staff_headers(decided, ANALYST),
              "X-VeriClaim-Role": "claims_handler", "X-VeriClaim-Reviewer": "Someone"}
    answer = review(decided, "CLM-SYN-002", forged, "override", decision="not_covered")
    assert (answer.status_code, answer.json()["detail"][:35]) == (403, "only the Claims handler can confirm")
    answer = review(decided, "CLM-SYN-002", HANDLER, "override", decision="not_covered")
    assert (answer.json()["role"], answer.json()["reviewer"]) == ("claims_handler", "Claire Martin")


def test_no_review_without_a_session(decided):
    body = {"decision_id": decision(decided, "CLM-SYN-002")["decision_id"], "action": "confirm", "reason": "checked"}
    decided.cookies.clear()
    assert decided.post("/admin/claims/CLM-SYN-002/reviews", json=body).status_code == 401


def test_a_claim_decided_again_needs_a_new_review(decided):
    """A review names the decision it was made on: a stale one is refused, and the new decision waits again."""
    seen = decision(decided, "CLM-SYN-002")["decision_id"]
    assert review(decided, "CLM-SYN-002", HANDLER, "override", decision="not_covered").status_code == 201
    decided.post("/admin/claims/CLM-SYN-002/rerun", params={"agent": "decision"})
    body = decision(decided, "CLM-SYN-002")
    assert (body["waiting_for"], body["reviews"]) == ("claims_handler", [])
    stale = {"decision_id": seen, "action": "override", "decision": "covered", "eligible_amount_eur": 1,
             "reason": "checked"}
    answer = decided.post("/admin/claims/CLM-SYN-002/reviews", json=stale, headers=as_staff(decided, HANDLER))
    assert (answer.status_code, answer.json()["detail"]) == (
        409, "the claim was decided again since: read the new decision first")


def test_an_override_pays_at_most_the_claimed_amount(decided):
    claimed = next(r for r in decided.get("/admin/claims").json() if r["claim_id"] == "CLM-SYN-002")[
        "estimated_amount_eur"]
    answer = review(decided, "CLM-SYN-002", HANDLER, "override", decision="covered", eligible_amount_eur=claimed + 0.01)
    assert (answer.status_code, answer.json()["detail"]) == (
        422, f"the eligible amount cannot be above the claimed amount ({claimed:,.2f} EUR)")
    answer = review(decided, "CLM-SYN-002", HANDLER, "override", decision="covered", eligible_amount_eur=claimed)
    assert answer.status_code == 201 and answer.json()["eligible_amount_eur"] == claimed


def test_a_handler_can_still_act_on_an_automatic_decision(decided):
    assert review(decided, "CLM-SYN-001", ANALYST, "clear_suspicion").status_code == 409
    assert review(decided, "CLM-SYN-001", HANDLER, "confirm").json()["decision"] == "covered"


def test_no_review_without_a_decision(loaded):
    body = {"decision_id": 1, "action": "confirm", "reason": "checked"}
    answer = loaded.post("/admin/claims/CLM-SYN-001/reviews", json=body, headers=as_staff(loaded, HANDLER))
    assert (answer.status_code, answer.json()["detail"]) == (409, "the claim has no decision yet")
    handler = as_staff(loaded, HANDLER)
    assert loaded.post("/admin/claims/CLM-NOPE/reviews", json=body, headers=handler).status_code == 404
