"""The Admin deletes a claim for good: everything it left goes, one line in `claim_deletions` says who, when and why.

Uses the vericlaim_test database; skipped when Postgres is not reachable.
"""

from __future__ import annotations

from sqlalchemy import text

from conftest import estimate_pdf, needs_postgres, photo, query, staff_headers
from vericlaim.db import init_db, new_session
from vericlaim.orchestrator import decide_claim

pytestmark = needs_postgres

REASON = "Test claim sent during the demo rehearsal."
FORM = {"policy_id": "POL-SYN-AUTO-001", "incident_date": "2026-11-17", "incident_type": "collision",
        "incident_location": "Casablanca", "estimated_amount_eur": "1850",
        "description": "Rear-ended at a red light, the rear bumper is dented.", "contact_email": "lina@example.com"}


def web_claim(client) -> str:
    """A claim sent from the portal with a photo and an estimate, decided, reviewed: rows in every table."""
    files = {"damage_closeup": ("damage.jpg", photo(), "image/jpeg"),
             "repair_estimate": ("estimate.pdf", estimate_pdf(), "application/pdf")}
    answer = client.post("/claims", data=FORM, files=files)
    assert answer.status_code == 201, answer.text
    claim_id = answer.json()["claim_id"]
    with new_session() as session:
        decide_claim(session, claim_id)
        session.commit()
    decision_id = client.get(f"/admin/claims/{claim_id}/decision").json()["decision_id"]
    body = {"decision_id": decision_id, "action": "override", "decision": "covered", "eligible_amount_eur": 1500,
            "reason": "Checked the photo and the estimate."}
    answer = client.post(f"/admin/claims/{claim_id}/reviews", json=body, headers=staff_headers(client, "handler"))
    assert answer.status_code == 201, answer.text
    return claim_id


def rows_left(claim_id: str) -> dict[str, int]:
    tables = ["claims", "evidences", "agent_runs", "decisions", "document_extractions", "claim_events", "email_outbox",
              "reviews"]
    return {t: query(f"select count(*) from {t} where claim_id = '{claim_id}'")[0][0] for t in tables}


def delete(client, claim_id: str, confirm: str | None = None, reason: str = REASON, headers=None):
    return client.post(f"/admin/claims/{claim_id}/delete", headers=headers or {},
                       json={"confirm": claim_id if confirm is None else confirm, "reason": reason})


def test_the_admin_deletes_a_claim_and_everything_it_left(loaded, tmp_path):
    claim_id = web_claim(loaded)
    before = rows_left(claim_id)
    assert all(before[t] for t in ("claims", "decisions", "reviews", "email_outbox")), before
    paths = query(f"select unnest(attachments) from claims where claim_id = '{claim_id}'")
    assert len(paths) == 2 and len(list((tmp_path / "uploads").rglob("*.*"))) == 2

    answer = delete(loaded, claim_id)
    assert answer.status_code == 200, answer.text
    out = answer.json()
    assert (out["claim_id"], out["actor"], out["role"], out["reason"]) == (claim_id, "admin", "admin", REASON)
    assert out["detail"]["policy_id"] == "POL-SYN-AUTO-001" and out["detail"]["files"] == 2
    assert out["detail"]["files_removed_from_disk"] == 2

    assert set(rows_left(claim_id).values()) == {0}
    assert query("select count(*) from attachment_files where path in ("
                 + ", ".join(f"'{p}'" for (p,) in paths) + ")")[0][0] == 0
    assert list((tmp_path / "uploads").rglob("*")) == []  # the files and their folder
    assert loaded.get(f"/admin/claims/{claim_id}").status_code == 404
    assert claim_id not in {c["claim_id"] for c in loaded.get("/admin/claims").json()}


def test_only_the_admin_can_delete(loaded):
    for user in ("handler", "analyst"):
        assert delete(loaded, "CLM-SYN-001", headers=staff_headers(loaded, user)).status_code == 403
    loaded.cookies.clear()
    assert delete(loaded, "CLM-SYN-001").status_code == 401
    assert rows_left("CLM-SYN-001")["claims"] == 1


def test_the_reference_must_be_typed_and_a_reason_given(loaded):
    assert delete(loaded, "CLM-SYN-001", confirm="CLM-SYN-002").status_code == 422
    assert delete(loaded, "CLM-SYN-001", confirm="").status_code == 422
    assert delete(loaded, "CLM-SYN-001", reason="test").status_code == 422
    assert delete(loaded, "CLM-SYN-001", reason="          x         ").status_code == 422
    assert rows_left("CLM-SYN-001")["claims"] == 1


def test_an_unknown_claim_is_404(loaded):
    assert delete(loaded, "CLM-NOPE").status_code == 404


def test_a_file_another_claim_also_lists_is_kept(loaded):
    """Deleting one claim never takes a file away from another claim."""
    (shared,) = query("select attachments[1] from claims where claim_id = 'CLM-SYN-001'")[0]
    with new_session() as session:
        session.execute(text("update claims set attachments = array_append(attachments, :p) "
                             "where claim_id = 'CLM-SYN-002'"), {"p": shared})
        session.commit()
    stored = query(f"select count(*) from attachment_files where path = '{shared}'")[0][0]
    assert stored == 1, "the synthetic claim's file is stored"
    assert delete(loaded, "CLM-SYN-001").status_code == 200
    assert query(f"select count(*) from attachment_files where path = '{shared}'")[0][0] == stored
    assert loaded.get(f"/admin/claims/CLM-SYN-002/files?path={shared}").status_code == 200


def test_the_record_of_deletions_is_listed_and_survives_a_demo_reset(loaded):
    assert delete(loaded, "CLM-SYN-003").status_code == 200
    listed = loaded.get("/admin/deletions")
    assert listed.status_code == 200
    first = listed.json()[0]
    assert (first["claim_id"], first["reason"]) == ("CLM-SYN-003", REASON)
    assert loaded.get("/admin/deletions", headers=staff_headers(loaded, "handler")).status_code == 403
    init_db(reset=True)
    assert query("select count(*) from claim_deletions where claim_id = 'CLM-SYN-003'")[0][0] >= 1
