"""The customer's timeline (stages.py): Received -> Being reviewed -> Expert assigned -> Decision, and the claims
handler who moves a claim on it from the workspace.

Uses the vericlaim_test database; skipped when Postgres is not reachable.
"""

from __future__ import annotations

import pytest

from conftest import estimate_pdf, needs_postgres, photo, query, staff_headers
from vericlaim.db import new_session
from vericlaim.orchestrator import decide_claim

pytestmark = needs_postgres

EMAIL = "lina@example.com"
FORM = {"policy_id": "POL-SYN-AUTO-001", "incident_date": "2026-11-17", "incident_type": "collision",
        "incident_location": "Casablanca", "estimated_amount_eur": "1850",
        "description": "Rear-ended at a red light, the rear bumper is dented.", "contact_email": EMAIL}


def web_claim(client) -> str:
    files = {"damage_closeup": ("damage.jpg", photo(), "image/jpeg"),
             "repair_estimate": ("estimate.pdf", estimate_pdf(), "application/pdf")}
    answer = client.post("/claims", data=FORM, files=files)
    assert answer.status_code == 201, answer.text
    return answer.json()["claim_id"]


def track(client, claim_id: str) -> dict:
    """What the customer sees, with no staff session."""
    from fastapi.testclient import TestClient

    with TestClient(client.app) as customer:
        answer = customer.post("/claims/track", json={"reference": claim_id, "email": EMAIL})
    assert answer.status_code == 200, answer.text
    return answer.json()


def set_stage(client, claim_id: str, who: str = "handler", **body):
    return client.post(f"/admin/claims/{claim_id}/stage", json=body, headers=staff_headers(client, who))


def where(body: dict) -> tuple:
    return body["stage"], body["by_person"], body["expert"]


def test_a_new_claim_is_received_then_moved_by_the_handler(client):
    claim_id = web_claim(client)
    assert track(client, claim_id)["stage"] in ("received", "reviewing")

    answer = set_stage(client, claim_id, stage="reviewing")
    assert answer.status_code == 200 and answer.json()["can_change"] is True
    assert where(track(client, claim_id)) == ("reviewing", True, None)

    answer = set_stage(client, claim_id, stage="expert", expert="  Cabinet Expertise Atlas  ")
    assert where(answer.json()) == ("expert", True, "Cabinet Expertise Atlas")
    seen = track(client, claim_id)
    assert where(seen) == ("expert", True, "Cabinet Expertise Atlas") and seen["expert_assigned"] is True
    assert "fraud" not in str(seen)

    # Back to 'being reviewed': the expert's name goes, the expert stays in the history.
    assert where(set_stage(client, claim_id, stage="reviewing", expert="ignored").json()) == ("reviewing", True, None)
    history = client.get(f"/admin/claims/{claim_id}/history").json()
    assert [e["detail"].get("what") for e in history if e["kind"] == "stage_changed"] == [
        "Being reviewed", "Expert assigned: Cabinet Expertise Atlas", "Being reviewed"]
    assert {e["role"] for e in history if e["kind"] == "stage_changed"} == {"claims_handler"}


def test_the_admin_can_change_the_stage_and_the_analyst_cannot(client):
    claim_id = web_claim(client)
    assert set_stage(client, claim_id, "admin", stage="expert").status_code == 200
    assert set_stage(client, claim_id, "analyst", stage="reviewing").status_code == 403
    client.cookies.clear()
    assert client.post(f"/admin/claims/{claim_id}/stage", json={"stage": "reviewing"}).status_code == 401


@pytest.mark.parametrize("body", [{"stage": "decided"}, {"stage": "received"}, {},
                                  {"stage": "expert", "expert": "x" * 121}])
def test_only_reviewing_or_expert_can_be_set(client, body):
    claim_id = web_claim(client)
    assert set_stage(client, claim_id, **body).status_code == 422


def test_an_unknown_claim_is_404(client):
    assert set_stage(client, "CLM-NOPE", stage="reviewing").status_code == 404
    assert client.get("/admin/claims/CLM-NOPE/stage").status_code == 404


def test_a_settled_decision_is_the_last_stage(client):
    claim_id = web_claim(client)
    set_stage(client, claim_id, stage="expert", expert="Atlas")
    with new_session() as session:
        decide_claim(session, claim_id)
        session.commit()
    assert track(client, claim_id)["stage"] == "expert"  # the person's stage holds until the decision is settled
    decision = client.get(f"/admin/claims/{claim_id}/decision").json()
    if decision["waiting_for"] == "fraud_analyst":
        body = {"decision_id": decision["decision_id"], "action": "clear_suspicion", "reason": "checked"}
        client.post(f"/admin/claims/{claim_id}/reviews", json=body, headers=staff_headers(client, "analyst"))
    body = {"decision_id": decision["decision_id"], "action": "override", "decision": "covered",
            "eligible_amount_eur": 1200, "reason": "The expert confirmed the damage."}
    answer = client.post(f"/admin/claims/{claim_id}/reviews", json=body, headers=staff_headers(client, "handler"))
    assert answer.status_code == 201, answer.text

    seen = track(client, claim_id)
    assert (seen["stage"], seen["outcome"], seen["amount_eur"], seen["expert_assigned"]) == (
        "decided", "covered", 1200.0, True)
    answer = set_stage(client, claim_id, stage="reviewing")
    assert (answer.status_code, answer.json()["detail"]) == (
        409, "the decision is settled: the customer already has it")
    assert client.get(f"/admin/claims/{claim_id}/stage").json()["can_change"] is False


def test_an_automatic_decision_is_shown_at_once_until_a_handler_takes_the_claim_back(loaded, fakes):
    from vericlaim.admin_api import run_agents_on_every_claim

    run_agents_on_every_claim()
    stage = loaded.get("/admin/claims/CLM-SYN-001/stage").json()
    assert (stage["stage"], stage["by_person"], stage["can_change"]) == ("decided", False, True)
    assert set_stage(loaded, "CLM-SYN-001", stage="expert").status_code == 200
    assert where(loaded.get("/admin/claims/CLM-SYN-001/stage").json()) == ("expert", True, None)
    assert query("select count(*) from claim_events where kind = 'stage_changed'")[0][0] == 1
