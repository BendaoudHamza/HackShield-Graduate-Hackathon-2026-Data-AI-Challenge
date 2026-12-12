"""The letter to the customer (letter.py): built from the cited records, signed by the system only for an automatic
acceptance, by a claims handler for everything else, in the customer's language, and never about fraud.

Uses the vericlaim_test database; skipped when Postgres is not reachable.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from conftest import needs_postgres, query, staff_headers
from vericlaim.db import ClaimRow, PolicyRow, new_session

pytestmark = needs_postgres

EMAIL = "lina@example.com"


def set_claim(claim_id: str, **values) -> None:
    with new_session() as session:
        session.execute(update(ClaimRow).where(ClaimRow.claim_id == claim_id).values(**values))
        session.commit()


@pytest.fixture()
def decided(loaded, fakes):
    """The 4 dataset claims, with an email address and the holder's name, run and decided: 001 covered and 004 not
    covered (automatic), 002 human review, 003 fraud review.
    """
    from vericlaim.admin_api import run_agents_on_every_claim

    for n in ("001", "002", "003", "004"):
        set_claim(f"CLM-SYN-{n}", contact_email=EMAIL)
    with new_session() as session:
        session.execute(update(PolicyRow).values(holder_name="Lina Haddad", vehicle_plate="AB-123-CD"))
        session.commit()
    run_agents_on_every_claim()
    return loaded


def letters(client, claim_id: str) -> list[dict]:
    answer = client.get(f"/admin/claims/{claim_id}/letters")
    assert answer.status_code == 200, answer.text
    return answer.json()


def sign(client, claim_id: str, letter_id: int, who: str = "handler"):
    return client.post(f"/admin/claims/{claim_id}/letters/{letter_id}/sign", headers=staff_headers(client, who))


def review(client, claim_id: str, who: str, action: str, **fields):
    decision = client.get(f"/admin/claims/{claim_id}/decision").json()
    body = {"decision_id": decision["decision_id"], "action": action, "reason": "checked", **fields}
    answer = client.post(f"/admin/claims/{claim_id}/reviews", json=body, headers=staff_headers(client, who))
    assert answer.status_code == 201, answer.text


def track(client, claim_id: str) -> dict:
    with TestClient(client.app) as customer:
        answer = customer.post("/claims/track", json={"reference": claim_id, "email": EMAIL})
    assert answer.status_code == 200, answer.text
    return answer.json()


def outbox(claim_id: str) -> list[tuple[str, str]]:
    return [(s, b) for s, b in query(f"select subject, body from email_outbox where claim_id = '{claim_id}' "
                                     "order by email_id")]


def test_an_automatic_acceptance_is_sent_at_once_with_the_amount_worked_out(decided):
    [letter] = letters(decided, "CLM-SYN-001")
    assert (letter["status"], letter["signed_by"], letter["outcome"], letter["amount_eur"]) == (
        "signed", None, "covered", 1550.0)
    body = letter["body"]
    for line in ("Hello Lina Haddad,", "We accept your claim CLM-SYN-001 and will pay you 1,550.00 EUR.",
                 "- Policy POL-SYN-AUTO-001, vehicle AB-123-CD", "- Your photos show the damage.",
                 "- Amount you claimed: 1,850.00 EUR", "- Minus your deductible: 300.00 EUR", "- We pay: 1,550.00 EUR",
                 "The clauses of your contract (general conditions, version 1)",
                 "accepted it automatically", "You can ask for a person to look at your claim again",
                 "(sent automatically)"):
        assert line in body, line
    assert '- C-05 Deductible: "When a covered claim is accepted' in body
    assert "DRAFT" not in body and "fraud" not in body.lower()
    assert set(letter["citations"]) >= {"ev-policy-deductible", "C-01", "C-05"}
    assert outbox("CLM-SYN-001")[-1][0] == "Your claim CLM-SYN-001: our decision"
    seen = track(decided, "CLM-SYN-001")
    assert (seen["stage"], seen["outcome"], seen["letter"]["body"]) == ("decided", "covered", body)


def test_an_automatic_refusal_waits_for_a_claims_handler_to_sign_it(decided):
    [draft] = letters(decided, "CLM-SYN-004")
    assert (draft["status"], draft["current"], draft["to_address"]) == ("draft", True, None)
    assert draft["body"].startswith("DRAFT, not sent")
    assert not [s for s, _ in outbox("CLM-SYN-004") if s.endswith("our decision")]  # nothing sent yet
    seen = track(decided, "CLM-SYN-004")
    assert (seen["stage"], seen["by_person"], seen["outcome"], seen["letter"]) == ("reviewing", True, None, None)

    assert sign(decided, "CLM-SYN-004", draft["letter_id"], "analyst").status_code == 403
    assert sign(decided, "CLM-SYN-004", draft["letter_id"], "admin").status_code == 403
    answer = sign(decided, "CLM-SYN-004", draft["letter_id"])
    assert answer.status_code == 200, answer.text
    signed = answer.json()
    assert (signed["status"], signed["to_address"], signed["email_sent"]) == ("signed", EMAIL, False)
    body = signed["body"]
    for line in ("We cannot pay your claim CLM-SYN-004: your contract does not cover a mechanical failure without "
                 "a collision.", "- You declared a mechanical failure, with no collision.",
                 '- C-02 Mechanical failure: "Mechanical failure without an insured collision is excluded',
                 f"{signed['signed_by']}, claims handler, checked this letter", "If you disagree",
                 "we answer within 2 months", "La Médiation de l'Assurance", "article L114-1"):
        assert line in body, line
    assert not body.startswith("DRAFT") and "fraud" not in body.lower()
    assert outbox("CLM-SYN-004")[-1] == (signed["subject"], body)
    seen = track(decided, "CLM-SYN-004")
    assert (seen["stage"], seen["outcome"], seen["letter"]["subject"]) == (
        "decided", "not_covered", "Your claim CLM-SYN-004: our decision")

    again = sign(decided, "CLM-SYN-004", draft["letter_id"])
    assert (again.status_code, again.json()["detail"]) == (409, "this letter is already signed")
    assert query("select count(*) from claim_events where kind = 'letter_signed'")[0][0] == 1


def test_a_refusal_after_a_fraud_review_gives_the_handlers_reason_and_never_the_suspicion(decided):
    assert letters(decided, "CLM-SYN-003") == []  # nobody has settled it: no letter yet
    review(decided, "CLM-SYN-003", "analyst", "clear_suspicion")
    assert letters(decided, "CLM-SYN-003") == []
    review(decided, "CLM-SYN-003", "handler", "override", decision="not_covered",
           reason="The repair estimate is dated before the accident, so it cannot price this damage.")
    [draft] = letters(decided, "CLM-SYN-003")
    assert draft["status"] == "draft" and draft["review_id"] is not None
    body = sign(decided, "CLM-SYN-003", draft["letter_id"]).json()["body"]
    assert "a claims handler reviewed it and found that your contract does not cover it" in body
    assert "- Our claims handler's reason: The repair estimate is dated before the accident" in body
    assert "The clauses of your contract" not in body  # a person's refusal rests on their reason, not the arbiter's
    for word in ("fraud", "suspicion", "signal", "score"):
        assert word not in body.lower(), word


def test_an_override_paid_by_a_person_shows_the_amount_they_set(decided):
    review(decided, "CLM-SYN-002", "handler", "override", decision="covered", eligible_amount_eur=1200,
           reason="The garage confirmed the repair on the phone.")
    assert track(decided, "CLM-SYN-002")["stage"] == "decided"  # an acceptance is shown at once
    [draft] = letters(decided, "CLM-SYN-002")
    body = sign(decided, "CLM-SYN-002", draft["letter_id"]).json()["body"]
    assert "We accept your claim CLM-SYN-002 and will pay you 1,200.00 EUR." in body
    assert "- Amount set by our claims handler after reviewing your claim: 1,200.00 EUR" in body
    assert "- C-01 Collision damage" in body and "If you disagree" not in body


def test_the_letter_is_in_the_customers_language(loaded, fakes):
    from vericlaim.admin_api import run_agents_on_every_claim

    set_claim("CLM-SYN-004", contact_email=EMAIL, locale="fr")
    run_agents_on_every_claim()
    [draft] = letters(loaded, "CLM-SYN-004")
    assert draft["body"].startswith("BROUILLON, non envoyé")
    signed = sign(loaded, "CLM-SYN-004", draft["letter_id"]).json()
    assert signed["subject"] == "Votre sinistre CLM-SYN-004 : notre décision"
    for line in ("Nous ne pouvons pas prendre en charge votre sinistre CLM-SYN-004 : votre contrat ne couvre pas une "
                 "panne mécanique sans collision.", "Si vous n'êtes pas d'accord", "sous 2 mois au plus",
                 "article L114-1 du Code des assurances", "gestionnaire sinistres, le "):
        assert line in signed["body"], line


def test_a_claim_decided_again_the_same_way_is_not_told_twice(decided):
    from vericlaim.orchestrator import decide_claim

    with new_session() as session:
        decide_claim(session, "CLM-SYN-001")
    [letter] = letters(decided, "CLM-SYN-001")
    assert letter["status"] == "signed" and letter["current"] is True
    assert len([s for s, _ in outbox("CLM-SYN-001") if s.endswith("our decision")]) == 1


def test_a_draft_of_an_older_decision_cannot_be_signed(decided):
    from vericlaim.orchestrator import decide_claim

    [old] = letters(decided, "CLM-SYN-004")
    with new_session() as session:
        decide_claim(session, "CLM-SYN-004")  # the same refusal again: its draft is written again for the new one
    [new] = letters(decided, "CLM-SYN-004")
    assert new["decision_id"] != old["decision_id"]
    answer = sign(decided, "CLM-SYN-004", old["letter_id"])
    assert (answer.status_code, answer.json()["detail"]) == (404, "letter not found")
    assert sign(decided, "CLM-SYN-004", new["letter_id"]).status_code == 200
