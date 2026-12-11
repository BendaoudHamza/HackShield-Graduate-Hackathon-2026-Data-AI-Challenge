"""The worklist (worklist.py): tags and alerts from facts already known, and who has each claim.

The rules are tested without a database; the routes use the vericlaim_test database and are skipped without
Postgres.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from conftest import needs_postgres, photo, staff_headers
from vericlaim.db import AttachmentFileRow, ClaimRow
from vericlaim.worklist import alerts_of, tags_of, waited

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


def claim(amount: float = 1850, days_old: int = 0, missing: list[str] | None = None,
          attachments: list[str] | None = None) -> ClaimRow:
    return ClaimRow(claim_id="CLM-T", status="received", estimated_amount_eur=amount,
                    missing_documents=missing or [], attachments=attachments or [],
                    created_at=NOW - timedelta(days=days_old))


def keys(tags) -> list[str]:
    return [t.key for t in tags]


def test_a_fresh_small_claim_is_only_new():
    assert keys(tags_of(claim(), reviewed=False, other_driver=False, now=NOW)) == ["new"]


def test_a_reviewed_or_older_claim_is_not_new():
    assert keys(tags_of(claim(), reviewed=True, other_driver=False, now=NOW)) == []
    assert keys(tags_of(claim(days_old=2), reviewed=False, other_driver=False, now=NOW)) == []


def test_the_amount_sets_large_loss_or_possible_total_loss():
    assert keys(tags_of(claim(4_999, 5), False, False, NOW)) == []
    assert keys(tags_of(claim(5_000, 5), False, False, NOW)) == ["large_loss"]
    tags = tags_of(claim(15_000, 5), False, False, NOW)
    assert keys(tags) == ["total_loss"] and "confirm with an expert" in tags[0].why


def test_another_driver_and_missing_documents_are_tagged_with_their_reason():
    tags = tags_of(claim(days_old=5, missing=["repair_estimate"]), False, True, NOW)
    assert keys(tags) == ["other_driver", "missing_docs"]
    assert "Fault is not known" in tags[0].why and tags[1].why == "Missing: Repair estimate"


def test_alerts_say_what_waits_and_for_how_long():
    path = "data/uploads/CLM-T/number_plate.jpg"
    files = {path: AttachmentFileRow(path=path, quality="low", detected_type="photo")}
    c = claim(days_old=3, missing=["repair_estimate"], attachments=[path])
    texts = [a.text for a in alerts_of(c, files, "claims_handler", NOW - timedelta(days=1), settled=False, now=NOW)]
    assert texts == ["Waiting for the claims handler — 1 day", "Repair estimate missing — 3 days",
                     "Customer to replace the number-plate photo — 3 days"]
    assert alerts_of(c, files, None, None, settled=True, now=NOW) == []


def test_waited_reads_well():
    assert [waited(0), waited(1), waited(4)] == ["today", "1 day", "4 days"]


# --------------------------------------------------------------------------- routes

FORM = {"policy_id": "POL-SYN-AUTO-001", "incident_date": "2026-11-17", "incident_type": "collision",
        "incident_location": "Casablanca", "estimated_amount_eur": "6200",
        "description": "Rear-ended at a red light, the rear bumper is dented.", "contact_email": "lina@example.com"}


def web_claim(client) -> str:
    files = {"damage_closeup": ("damage.jpg", photo(), "image/jpeg")}
    answer = client.post("/claims", data=FORM, files=files)
    assert answer.status_code == 201, answer.text
    return answer.json()["claim_id"]


def assign(client, claim_id: str, who: str, username: str | None):
    return client.post(f"/admin/claims/{claim_id}/assign", json={"username": username},
                       headers=staff_headers(client, who))


@needs_postgres
def test_the_list_and_the_claim_carry_tags_alerts_and_no_assignee(client):
    claim_id = web_claim(client)
    row = next(r for r in client.get("/admin/claims").json() if r["claim_id"] == claim_id)
    assert row["assigned"] is None
    assert [t["key"] for t in row["tags"]] == ["new", "large_loss", "missing_docs"]
    assert "Repair estimate missing — today" in [a["text"] for a in row["alerts"]]
    detail = client.get(f"/admin/claims/{claim_id}").json()
    assert detail["tags"] == row["tags"] and detail["vehicle_model"] is None


@needs_postgres
def test_a_handler_takes_a_claim_and_lets_it_go(client):
    claim_id = web_claim(client)
    answer = assign(client, claim_id, "handler", "handler")
    assert answer.status_code == 200 and answer.json() == {
        "username": "handler", "name": "Claire Martin", "role": "claims_handler"}
    row = next(r for r in client.get("/admin/claims").json() if r["claim_id"] == claim_id)
    assert row["assigned"]["name"] == "Claire Martin"
    assert assign(client, claim_id, "analyst", None).status_code == 403  # not theirs to let go
    assert assign(client, claim_id, "handler", None).json() is None
    history = client.get(f"/admin/claims/{claim_id}/history").json()
    assert [e["detail"]["what"] for e in history if e["kind"] == "assigned"] == [
        "Unassigned", "Assigned to Claire Martin"]


@needs_postgres
def test_only_the_admin_gives_a_claim_to_someone_else(client):
    claim_id = web_claim(client)
    assert assign(client, claim_id, "handler", "analyst").status_code == 403
    assert assign(client, claim_id, "admin", "analyst").json()["name"] == "Karim Benali"
    assert assign(client, claim_id, "admin", "admin").status_code == 422  # the admin does not review
    assert assign(client, claim_id, "admin", "nobody").status_code == 422
    assert assign(client, "CLM-NOPE", "admin", "analyst").status_code == 404


@needs_postgres
def test_the_staff_list_has_the_reviewers_only(client):
    roles = {p["role"] for p in client.get("/admin/staff").json()}
    assert roles == {"claims_handler", "fraud_analyst"}


@needs_postgres
def test_the_messages_are_the_emails_sent_to_the_customer(client):
    claim_id = web_claim(client)
    messages = client.get(f"/admin/claims/{claim_id}/messages").json()
    assert len(messages) == 1 and claim_id in messages[0]["subject"]
    assert messages[0]["to_address"] == "lina@example.com"
    assert client.get("/admin/claims/CLM-NOPE/messages").status_code == 404
