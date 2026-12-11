"""Step 2 end to end on Postgres (vericlaim_test), with a fake detector: dataset claims, portal claims, re-runs,
reused photos, and the evidences endpoint.
"""

from __future__ import annotations

from conftest import FakeDetector, box, needs_postgres, photo, query, scene
from vericlaim.agents.image_agent import AgentConfig
from vericlaim.analyse import run_image_agent
from vericlaim.db import new_session
from vericlaim.evidence_store import claims_to_analyse
from vericlaim.intake import TOO_SMALL_NOTE

pytestmark = needs_postgres

FORM = {"policy_id": "POL-SYN-AUTO-001", "contact_email": "claimant@example.com",
        "incident_date": "2026-11-17", "incident_type": "collision",
        "description": "Lateral impact while parking.", "estimated_amount_eur": "1850"}


def analyse_all(detector) -> dict[str, str]:
    """Run the image agent on every 'received' claim. Returns claim_id -> run status."""
    with new_session() as session:
        return {c.claim_id: run_image_agent(session, c, detector, AgentConfig()).status
                for c in claims_to_analyse(session)}


def send(client, **photos) -> str:
    """Send a portal claim with the given photos (slot -> JPEG bytes); returns its claim id."""
    files = {slot: (f"{slot}.jpg", content, "image/jpeg") for slot, content in photos.items()}
    return client.post("/claims", data=FORM, files=files).json()["claim_id"]


def evidence_ids(client, claim_id: str) -> list[str]:
    """The image agent's record ids (step 1's ev-form-* and ev-policy-* records are left out)."""
    return [e["evidence_id"] for e in client.get(f"/claims/{claim_id}/evidences").json()["evidences"]
            if e["evidence_id"].startswith("ev-image")]


def test_dataset_claims_get_their_svg_records(loaded):
    """The 4 dataset claims run without error; CLM-SYN-001's drawing gives the left front door zone."""
    assert set(analyse_all(FakeDetector()).values()) == {"ok"}
    body = loaded.get("/claims/CLM-SYN-001/evidences").json()
    (record,) = [e for e in body["evidences"] if e["evidence_id"].startswith("ev-image")]
    assert record["evidence_id"] == "ev-image-damage-left-side-damage"
    assert record["attributes"]["zone"] == "portiere avant gauche"
    assert [(r["agent"], r["status"], r["evidence_count"]) for r in body["runs"]
            if r["agent"] == "image_agent"] == [("image_agent", "ok", 1)]
    assert evidence_ids(loaded, "CLM-SYN-004") == []  # only a repair estimate: nothing for the image agent


def test_running_again_replaces_the_records(loaded):
    analyse_all(FakeDetector())
    analyse_all(FakeDetector())
    assert query("select count(*) from evidences where claim_id = 'CLM-SYN-001' and agent = 'image_agent'")[0][0] == 1
    assert query("select count(*) from agent_runs where claim_id = 'CLM-SYN-001' and agent = 'image_agent'")[0][0] == 2


def test_portal_claim_photos(client):
    """Close-up with a dent, clear whole-car photo, number plate skipped; the photo hashes are stored."""
    claim_id = send(client, damage_closeup=scene(1), whole_car=scene(2), number_plate=scene(3))
    analyse_all(FakeDetector([box("dent", 0.9)]))
    assert evidence_ids(client, claim_id) == ["ev-image-damage-closeup-dent-1", "ev-image-whole-car-dent-1"]
    hashed = query(f"select count(*) from attachment_files where path like '%{claim_id}%' and phash is not null")
    assert hashed[0][0] == 2


def test_small_photo_is_analysed_and_keeps_its_low_quality_flag(client):
    """A whole-car photo under 640 px is still analysed, and its records say it is low quality. A photo that is
    too dark is still skipped.
    """
    small = send(client, damage_closeup=scene(1), whole_car=scene(2, size=(679, 451)))
    dark = send(client, damage_closeup=scene(3), whole_car=photo(brightness=40))
    analyse_all(FakeDetector([box("dent", 0.9)]))
    records = {e["evidence_id"]: e["attributes"] for e in client.get(f"/claims/{small}/evidences").json()["evidences"]}
    assert records["ev-image-whole-car-dent-1"]["photo_quality"] == "low"
    assert records["ev-image-whole-car-dent-1"]["quality_note"] == TOO_SMALL_NOTE
    assert "photo_quality" not in records["ev-image-damage-closeup-dent-1"]
    assert evidence_ids(client, dark) == ["ev-image-damage-closeup-dent-1"]


def test_photo_reused_from_an_earlier_claim(client):
    """The second claim re-sends the first claim's close-up, recompressed: 'reused', naming the first claim."""
    first = send(client, damage_closeup=scene(7))
    second = send(client, damage_closeup=scene(7, quality=60))
    analyse_all(FakeDetector())
    evidences = client.get(f"/claims/{second}/evidences").json()["evidences"]
    reused = next(e for e in evidences if e["evidence_id"] == "ev-image-damage-closeup-reused")
    assert reused["attributes"]["other_claim_id"] == first
    assert "ev-image-damage-closeup-reused" not in evidence_ids(client, first)


def test_model_failure_is_logged_and_the_claim_continues(client):
    claim_id = send(client, damage_closeup=scene(1))
    assert analyse_all(FakeDetector(error=FileNotFoundError("damage model weights not found"))) == {claim_id: "error"}
    run = next(r for r in client.get(f"/claims/{claim_id}/evidences").json()["runs"] if r["agent"] == "image_agent")
    assert run["status"] == "error" and "weights not found" in run["errors"][0]


def test_unknown_claim_is_404(client):
    assert client.get("/claims/CLM-NOPE/evidences").status_code == 404
