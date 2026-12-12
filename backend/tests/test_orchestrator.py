"""Spec 003, the pipeline around the decision: the run and decide commands (AC2), a portal claim decided after it is
sent (AC7), a crashing agent (AC8), the decision endpoint (AC9), re-runs, and a claim that fails outside its agents
(logged and stored, and the other claims still run). Fake models only; skipped without Postgres.
"""

from __future__ import annotations

import pytest

from conftest import REPO, fake_models, needs_postgres, query, scene
from vericlaim import orchestrator
from vericlaim.__main__ import main
from vericlaim.config import get_settings
from vericlaim.db import new_session

pytestmark = needs_postgres

ADMIN = {"X-VeriClaim-Role": "admin"}
ESTIMATE = (REPO / "data" / "sample-claim" / "repair-estimate.txt").read_bytes() + b"\n"  # not CLM-SYN-001's bytes
FORM = {"policy_id": "POL-SYN-AUTO-001", "incident_date": "2026-11-17", "incident_type": "collision",
        "description": "Scraped a pillar while parking; the front left wing is damaged.",
        "estimated_amount_eur": "1850", "contact_email": "driver@example.com"}


@pytest.fixture()
def on_submit(monkeypatch):
    """The agents and the decision run after a portal claim is sent (the tests switch this off by default)."""
    settings = get_settings()
    monkeypatch.setattr(settings, "analyse_on_submit", True)
    monkeypatch.setattr(settings, "extract_on_submit", True)


def decisions(claim_id: str) -> int:
    return query(f"select count(*) from decisions where claim_id = '{claim_id}'")[0][0]


def failed_decisions(claim_id: str) -> list[list[str]]:
    return [r[0] for r in query(f"select errors from agent_runs where claim_id = '{claim_id}' "
                                "and agent = 'decision' and status = 'error'")]


# --------------------------------------------------------------------------- the commands (AC2)


def test_the_run_command_writes_one_file_per_claim_and_exits_0(client, fakes, tmp_path, capsys):
    assert main(["run", "--results", str(tmp_path)]) == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == [f"CLM-SYN-00{n}.json" for n in range(1, 5)]
    out = capsys.readouterr().out
    assert sum(line.endswith("  ok") for line in out.splitlines()) == 4 and "4/4 as expected" in out


def test_the_run_command_exits_1_when_a_decision_differs(client, fakes, tmp_path, capsys, monkeypatch):
    import vericlaim.__main__ as cli

    real = cli.differences
    monkeypatch.setattr(cli, "differences", lambda record, expected: real(record, expected) + (
        ["route: expected something else"] if record.claim_id == "CLM-SYN-002" else []))
    assert main(["run", "--results", str(tmp_path)]) == 1
    assert "CLM-SYN-002" in next(line for line in capsys.readouterr().out.splitlines() if "DIFFERS" in line)


def test_a_claim_that_fails_outside_its_agents_does_not_stop_the_run(client, fakes, tmp_path, capsys, monkeypatch):
    """The decision step raises on CLM-SYN-002: the other three are decided and written, the failure is stored as a
    failed "decision" run, and the command exits 1.
    """
    real = orchestrator.decide_claim

    def broken(session, claim_id, *search):
        if claim_id == "CLM-SYN-002":
            raise RuntimeError("the arbiter broke")
        return real(session, claim_id, *search)

    monkeypatch.setattr(orchestrator, "decide_claim", broken)
    assert main(["run", "--results", str(tmp_path)]) == 1
    assert sorted(p.name for p in tmp_path.iterdir()) == ["CLM-SYN-001.json", "CLM-SYN-003.json", "CLM-SYN-004.json"]
    assert "CLM-SYN-002  ERROR: no decision" in capsys.readouterr().out
    assert failed_decisions("CLM-SYN-002") == [["RuntimeError: the arbiter broke"]]


def test_decide_decides_the_stored_claims_again(loaded, fakes, capsys):
    assert main(["decide"]) == 0
    assert [decisions(f"CLM-SYN-00{n}") for n in range(1, 5)] == [1, 1, 1, 1]
    assert main(["decide", "--claim", "CLM-NOPE"]) == 1


# --------------------------------------------------------------------------- the portal (AC7) and a crash (AC8)


def test_a_portal_claim_is_decided_after_it_is_sent(loaded, fakes, on_submit):
    """A damaged photo and an estimate, sent from the portal: the agents run and the claim is decided, with no other
    call (the test client runs the background task before it returns).
    """
    files = {"damage_closeup": ("damage_closeup.jpg", scene(1), "image/jpeg"),
             "repair_estimate": ("repair_estimate.txt", ESTIMATE, "text/plain")}
    claim_id = loaded.post("/claims", data=FORM, files=files).json()["claim_id"]
    body = loaded.get(f"/admin/claims/{claim_id}/decision", headers=ADMIN).json()
    record = body["record"]
    assert (record["decision"], record["route"], record["eligible_amount_eur"]) == ("covered", "automatic", 1550.0)
    assert body["times_decided"] == 1
    assert {r[0] for r in query(f"select agent from agent_runs where claim_id = '{claim_id}'")} >= {
        "form_agent", "image_agent", "document_agent"}


def test_a_crashing_agent_gives_an_error_record_and_a_person(loaded, monkeypatch):
    """AC8: the image agent raises. No exception: an error record, an error run, and rule 4 sends it to a person."""
    def crash(*args, **kwargs):
        raise RuntimeError("the image agent crashed")

    monkeypatch.setattr(orchestrator, "run_image_agent", crash)
    with new_session() as session:
        record = orchestrator.run_claim(session, "CLM-SYN-001", fake_models(), get_settings())
    assert (record.rule, record.route, record.decision) == (4, "human_review", "undetermined")
    failed = query("select attributes->>'error_state' from evidences "
                   "where claim_id = 'CLM-SYN-001' and evidence_id = 'ev-image-agent-failed'")
    assert failed == [("extraction_failed",)]
    assert query("select status from agent_runs where claim_id = 'CLM-SYN-001' and agent = 'image_agent'") == [
        ("error",)]


def test_a_failing_decision_after_a_portal_claim_is_stored_not_lost(loaded, fakes, on_submit, monkeypatch, caplog):
    """The background run after sending a claim: the decision step raises. Nothing reaches the caller; the error is
    logged and stored as a failed "decision" run, which the Operations page lists.
    """
    def broken(session, claim_id, *search):
        raise RuntimeError("the arbiter broke")

    monkeypatch.setattr(orchestrator, "decide_claim", broken)
    orchestrator.run_after_submit("CLM-SYN-001")
    assert decisions("CLM-SYN-001") == 0
    assert failed_decisions("CLM-SYN-001") == [["RuntimeError: the arbiter broke"]]
    assert "claim CLM-SYN-001: no decision" in caplog.text
    decision = next(a for a in loaded.get("/admin/operations").json()["agents"] if a["agent"] == "decision")
    assert decision["error"] == 1


# --------------------------------------------------------------------------- the workspace (AC9, re-runs, reset)


def test_the_decision_endpoint_gives_the_latest_decision_and_its_store(loaded, fakes):
    """AC9: 404 before any decision; then the latest one, the EvidenceStore it read, and how many there were."""
    answer = loaded.get("/admin/claims/CLM-SYN-001/decision", headers=ADMIN)
    assert (answer.status_code, answer.json()["detail"]) == (404, "no decision yet")
    assert loaded.get("/admin/claims/CLM-NOPE/decision", headers=ADMIN).status_code == 404
    for _ in range(2):
        assert loaded.post("/admin/claims/CLM-SYN-001/rerun", params={"agent": "decision"},
                           headers=ADMIN).status_code == 202
    body = loaded.get("/admin/claims/CLM-SYN-001/decision", headers=ADMIN).json()
    assert body["times_decided"] == 2 and body["record"]["claim_id"] == body["store"]["claim_id"] == "CLM-SYN-001"
    row = next(r for r in loaded.get("/admin/claims").json() if r["claim_id"] == "CLM-SYN-001")
    assert row["decision"]["decision"] == body["record"]["decision"]


def test_the_side_reader_can_be_run_again_from_the_workspace(loaded, monkeypatch):
    """Re-run "side": the description is read again, then the claim is decided again."""
    import vericlaim.admin_api as admin_api

    class Reader:
        name = "fake-side-model"

        def __init__(self, settings):
            pass

        def read(self, text):
            return {"front_rear": "front", "left_right": "left"}

    monkeypatch.setattr(admin_api, "OllamaSideModel", Reader)
    assert loaded.post("/admin/claims/CLM-SYN-001/rerun", params={"agent": "side"}, headers=ADMIN).status_code == 202
    side = query("select attributes->>'front_rear', attributes->>'reader' from evidences "
                 "where claim_id = 'CLM-SYN-001' and evidence_id = 'ev-form-description-side'")
    assert side == [("front", "fake-side-model")] and decisions("CLM-SYN-001") == 1


def test_after_a_reset_every_claim_is_decided_even_if_one_fails(loaded, fakes, monkeypatch):
    """The reset's background run: CLM-SYN-002 fails outside its agents, the three others are still decided."""
    import vericlaim.admin_api as admin_api

    real = admin_api.run_claim

    def run_claim(session, claim_id, models, settings):
        if claim_id == "CLM-SYN-002":
            raise RuntimeError("the database went away")
        return real(session, claim_id, models, settings)

    monkeypatch.setattr(admin_api, "run_claim", run_claim)
    admin_api.run_agents_on_every_claim()
    assert [decisions(f"CLM-SYN-00{n}") for n in range(1, 5)] == [1, 0, 1, 1]
    assert failed_decisions("CLM-SYN-002") == [["RuntimeError: the database went away"]]
