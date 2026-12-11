"""The customer's contact details, the confirmation email, and the 'Track my claim' page.

Uses the vericlaim_test database; skipped when Postgres is not reachable.
"""

from __future__ import annotations

import pytest

from conftest import needs_postgres, photo, query

pytestmark = needs_postgres

FORM = {"policy_id": "POL-SYN-AUTO-001", "incident_date": "2026-11-17", "incident_type": "collision",
        "incident_location": "Casablanca", "estimated_amount_eur": "1850",
        "description": "Rear-ended at a red light, the rear bumper is dented.", "contact_email": "Lina@Example.com"}


def send(client, **changes):
    return client.post("/claims", data={**FORM, **changes})


@pytest.mark.parametrize("email", ["", "lina", "lina@", "@example.com", "lina@example"])
def test_a_claim_needs_a_valid_email(client, email):
    assert send(client, contact_email=email).status_code == 422


def test_the_email_is_required(client):
    data = {k: v for k, v in FORM.items() if k != "contact_email"}
    assert client.post("/claims", data=data).status_code == 422


def test_a_bad_phone_is_refused_and_an_empty_one_is_fine(client):
    assert send(client, contact_phone="call me").status_code == 422
    assert send(client, contact_phone="").status_code == 201
    assert send(client, contact_phone="+212 6 12 34 56 78").status_code == 201


def test_the_confirmation_email_is_queued_in_the_customer_language(client):
    claim_id = send(client, locale="fr").json()["claim_id"]
    rows = query(f"select to_address, subject, body, sent from email_outbox where claim_id = '{claim_id}'")
    assert len(rows) == 1
    to, subject, body, sent = rows[0]
    assert to == "Lina@Example.com"
    assert subject == f"Votre déclaration {claim_id} est bien reçue"
    assert f"/track?ref={claim_id}" in body
    assert sent is False  # no mail server in the tests: kept in the outbox


def test_the_claim_can_be_tracked_with_its_reference_and_email(client):
    claim_id = send(client).json()["claim_id"]
    client.cookies.clear()  # the customer has no staff session
    answer = client.post("/claims/track", json={"reference": claim_id.lower(), "email": " lina@example.com "})
    assert answer.status_code == 200
    body = answer.json()
    assert body["claim_id"] == claim_id
    assert body["stage"] in ("received", "reviewing")
    assert "fraud" not in answer.text


def test_a_wrong_email_or_reference_gives_the_same_404(client):
    claim_id = send(client).json()["claim_id"]
    client.cookies.clear()
    wrong_email = client.post("/claims/track", json={"reference": claim_id, "email": "other@example.com"})
    wrong_ref = client.post("/claims/track", json={"reference": "CLM-WEB-NOPE", "email": "lina@example.com"})
    assert wrong_email.status_code == wrong_ref.status_code == 404
    assert wrong_email.json() == wrong_ref.json()


def test_the_customer_can_replace_a_file_after_sending(client):
    """A photo added later replaces nothing, clears 'no photo of the damage' and is kept in the history."""
    sent = send(client).json()
    assert "damage_photo" in sent["missing_documents"]
    client.cookies.clear()
    answer = client.post("/claims/track/files", data={"reference": sent["claim_id"], "email": "lina@example.com",
                                                       "slot": "damage_closeup"},
                         files={"file": ("new.jpg", photo(), "image/jpeg")})
    assert answer.status_code == 200
    body = answer.json()
    assert "damage_photo" not in body["missing_documents"]
    assert [f["slot"] for f in body["files"]] == ["damage_closeup"]
    events = query(f"select kind, actor from claim_events where claim_id = '{sent['claim_id']}'")
    assert events == [("file_added", "customer")]


def test_a_file_cannot_be_added_with_the_wrong_email(client):
    sent = send(client).json()
    client.cookies.clear()
    answer = client.post("/claims/track/files", data={"reference": sent["claim_id"], "email": "x@example.com",
                                                       "slot": "damage_closeup"},
                         files={"file": ("new.jpg", photo(), "image/jpeg")})
    assert answer.status_code == 404
