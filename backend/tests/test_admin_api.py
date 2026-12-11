"""The admin workspace API (/admin): reads for the three roles, actions for the Admin role only.

Uses the vericlaim_test database; skipped when Postgres is not reachable.
"""

from __future__ import annotations

from conftest import DATASET, FakeDetector, FakeLocator, needs_postgres, query, staff_headers

pytestmark = needs_postgres

ADMIN: dict[str, str] = {}  # the test client is signed in as admin
NEW_CONTRACT = (b"# Synthetic Auto Policy v2\n\n## Clause C-01 - Collision damage\n\nCovered.\n\n"
                b"## Clause C-06 - Theft\n\nTheft is covered when the car was locked.\n")


# --------------------------------------------------------------------------- claims


def test_claims_list_shows_every_claim_with_its_step_1_result(loaded):
    """The 4 synthetic claims, each with its status, files, records and the last run of each agent."""
    rows = loaded.get("/admin/claims").json()
    assert [r["claim_id"] for r in rows] == ["CLM-SYN-004", "CLM-SYN-003", "CLM-SYN-002", "CLM-SYN-001"]  # newest first
    first = rows[-1]
    assert first["policy_id"] == "POL-SYN-AUTO-001"
    assert first["incident_type"] == "collision"
    assert first["file_count"] == 2
    assert first["evidence_count"] == 11  # step 1's form, file and policy records
    assert list(first["last_runs"]) == ["form_agent"]


def test_claims_list_can_be_filtered_by_status(loaded):
    """?status=human_review returns only the claims step 1 sent to a person."""
    expected = sorted(r[0] for r in query("select claim_id from claims where status = 'human_review'"))
    rows = loaded.get("/admin/claims", params={"status": "human_review"}).json()
    assert sorted(r["claim_id"] for r in rows) == expected


def test_claim_detail_has_the_form_the_files_and_the_policy(loaded):
    """Everything the claim page shows that the existing routes do not give."""
    claim = loaded.get("/admin/claims/CLM-SYN-001").json()
    assert claim["description"]
    assert claim["incident_date"] == "2026-11-17"
    assert [f["path"] for f in claim["files"]] == ["data/sample-claim/damage-left-side.svg",
                                                   "data/sample-claim/repair-estimate.txt"]
    assert claim["files"][0]["detected_type"] == "svg"
    assert claim["files"][0]["stored"] is True
    assert claim["policy"]["policy_id"] == "POL-SYN-AUTO-001"
    assert claim["policy"]["contract_version"] == 1
    assert loaded.get("/admin/claims/CLM-NOPE").status_code == 404


def test_a_file_is_served_with_its_bytes_and_the_safety_headers(loaded):
    """The SVG of a claim comes back as it was stored, sandboxed so a script inside it cannot run."""
    answer = loaded.get("/admin/claims/CLM-SYN-001/files", params={"path": "data/sample-claim/damage-left-side.svg"})
    assert answer.status_code == 200
    assert answer.content == (DATASET.parent / "sample-claim" / "damage-left-side.svg").read_bytes()
    assert answer.headers["content-type"].startswith("image/svg+xml")
    assert answer.headers["x-content-type-options"] == "nosniff"
    assert answer.headers["content-security-policy"] == "sandbox"


def test_a_file_of_another_claim_is_not_served(loaded):
    """CLM-SYN-002 only lists the front bumper drawing, so the left side drawing is not found through it."""
    answer = loaded.get("/admin/claims/CLM-SYN-002/files", params={"path": "data/sample-claim/damage-left-side.svg"})
    assert answer.status_code == 404


# --------------------------------------------------------------------------- policies


def test_policies_list_has_the_contract_version_and_the_claims(loaded):
    """The 4 policies, each with its contract version and how many claims use it."""
    rows = {p["policy_id"]: p for p in loaded.get("/admin/policies").json()}
    assert sorted(rows) == ["POL-SYN-AUTO-001", "POL-SYN-AUTO-002", "POL-SYN-AUTO-003", "POL-SYN-AUTO-004"]
    assert rows["POL-SYN-AUTO-004"]["coverage"] == ["third_party_liability"]
    assert rows["POL-SYN-AUTO-001"]["contract_version"] == 1
    assert rows["POL-SYN-AUTO-001"]["claim_count"] == 1


def _new_policy(**changes):
    """A valid new policy, with some fields changed."""
    return {"policy_id": "POL-ADMIN-001", "product": "auto-standard", "effective_from": "2026-01-01",
            "effective_to": "2026-12-31", "coverage": ["collision_damage", "glass"], "deductible_eur": 250,
            "contract_version": 1, **changes}


def test_admin_adds_a_policy_that_the_portal_finds_at_once(loaded):
    """A new policy is stored and the portal's policy check finds it."""
    answer = loaded.post("/admin/policies", json=_new_policy(), headers=ADMIN)
    assert answer.status_code == 201
    check = loaded.get("/policies/POL-ADMIN-001", params={"incident_type": "glass"}).json()
    assert check["found"] and check["type_covered"] and check["deductible_eur"] == 250


def test_adding_a_policy_is_refused_when_it_is_wrong(loaded):
    """Existing id: 409. Unknown guarantee or contract version, or dates the wrong way round: 422."""
    assert loaded.post("/admin/policies", json=_new_policy(policy_id="POL-SYN-AUTO-001"),
                       headers=ADMIN).status_code == 409
    assert loaded.post("/admin/policies", json=_new_policy(coverage=["meteorites"]), headers=ADMIN).status_code == 422
    assert loaded.post("/admin/policies", json=_new_policy(contract_version=9), headers=ADMIN).status_code == 422
    assert loaded.post("/admin/policies", json=_new_policy(effective_to="2025-01-01"),
                       headers=ADMIN).status_code == 422


def test_only_the_admin_adds_a_policy(loaded):
    """A claims handler gets 403; a request without a session gets 401."""
    handler = staff_headers(loaded, "handler")
    assert loaded.post("/admin/policies", json=_new_policy(), headers=handler).status_code == 403
    loaded.cookies.clear()
    assert loaded.post("/admin/policies", json=_new_policy()).status_code == 401


# --------------------------------------------------------------------------- contract


def test_contract_versions_and_clauses(loaded):
    """Version 1 with its 5 clauses, in order, quoted word for word."""
    [version] = loaded.get("/admin/contracts").json()
    assert {k: version[k] for k in ("version", "title", "source_name", "clause_count", "policy_count")} == {
        "version": 1, "title": "Synthetic Auto Policy", "source_name": "auto-policy-synthetic.md", "clause_count": 5,
        "policy_count": 4}
    clauses = loaded.get("/admin/contracts/1").json()
    assert [c["clause_id"] for c in clauses] == ["C-01", "C-02", "C-03", "C-04", "C-05"]
    assert clauses[1]["text"] == "Mechanical failure without an insured collision is excluded from " \
                                 "`collision_damage` coverage."
    assert loaded.get("/admin/contracts/7").status_code == 404


def test_uploading_a_contract_makes_the_next_version(loaded):
    """Version 2 is stored; version 1 is unchanged; the same file again is refused with 409."""
    files = {"file": ("auto-policy-v2.md", NEW_CONTRACT, "text/markdown")}
    answer = loaded.post("/admin/contracts", files=files, headers=ADMIN)
    assert answer.status_code == 201
    assert answer.json()["version"] == 2 and answer.json()["clause_count"] == 2
    assert [c["clause_id"] for c in loaded.get("/admin/contracts/2").json()] == ["C-01", "C-06"]
    assert len(loaded.get("/admin/contracts/1").json()) == 5
    assert loaded.post("/admin/contracts", files=files, headers=ADMIN).status_code == 409


def test_uploading_something_that_is_not_a_contract_is_refused(loaded):
    """No clause heading, or bytes that are not text: 400 with the reason. Without the admin role: 403."""
    no_clause = loaded.post("/admin/contracts", files={"file": ("notes.md", b"# Notes\n\nhello\n")}, headers=ADMIN)
    assert no_clause.status_code == 400 and "no clause" in no_clause.json()["detail"]
    pdf = loaded.post("/admin/contracts", files={"file": ("c.pdf", b"%PDF-1.7\n\xff\xfe\x00")}, headers=ADMIN)
    assert pdf.status_code == 400
    files = {"file": ("auto-policy-v2.md", NEW_CONTRACT)}
    assert loaded.post("/admin/contracts", files=files, headers=staff_headers(loaded, "handler")).status_code == 403
    assert query("select count(*) from contract_versions") == [(1,)]


# --------------------------------------------------------------------------- re-run, operations, reset


def test_admin_reruns_the_image_agent_on_one_claim(loaded, monkeypatch):
    """The run is stored with its time, and its records appear in the claim's evidence."""
    import vericlaim.admin_api as admin_api

    monkeypatch.setattr(admin_api, "image_models", lambda: (FakeDetector(), FakeLocator()))
    answer = loaded.post("/admin/claims/CLM-SYN-001/rerun", params={"agent": "image"}, headers=ADMIN)
    assert answer.status_code == 202
    runs = query("select agent, status, seconds from agent_runs "
                 "where claim_id = 'CLM-SYN-001' and agent not in ('form_agent', 'policy_rag')")
    assert [(r[0], r[1]) for r in runs] == [("image_agent", "ok")]  # the decision's clause search is logged apart
    assert runs[0][2] is not None
    row = next(r for r in loaded.get("/admin/claims").json() if r["claim_id"] == "CLM-SYN-001")
    assert row["evidence_count"] > 0 and row["last_runs"]["image_agent"]["status"] == "ok"


def test_rerun_is_refused_for_an_unknown_agent_a_claim_or_a_role(loaded):
    """Unknown agent: 422. Unknown claim: 404. Not admin: 403."""
    assert loaded.post("/admin/claims/CLM-SYN-001/rerun", params={"agent": "video"},
                       headers=ADMIN).status_code == 422
    assert loaded.post("/admin/claims/CLM-NOPE/rerun", params={"agent": "image"}, headers=ADMIN).status_code == 404
    assert loaded.post("/admin/claims/CLM-SYN-001/rerun", params={"agent": "image"},
                       headers=staff_headers(loaded, "handler")).status_code == 403


def test_operations_counts_runs_failures_and_time_per_agent(loaded):
    """Two image runs, one of them failed, and the claims per status."""
    from sqlalchemy import text

    from vericlaim.db import get_engine

    with get_engine().begin() as conn:
        conn.execute(text("insert into agent_runs (claim_id, agent, status, model, evidence_count, errors, seconds) "
                          "values ('CLM-SYN-001', 'image_agent', 'ok', 'm', 3, '{}', 1.5), "
                          "('CLM-SYN-003', 'image_agent', 'error', 'm', 0, '{\"a.jpg: no weights\"}', 0.5)"))
    ops = loaded.get("/admin/operations").json()
    image = next(a for a in ops["agents"] if a["agent"] == "image_agent")
    assert (image["runs"], image["ok"], image["error"], image["mean_seconds"]) == (2, 1, 1, 1.0)
    assert image["last_errors"] == ["CLM-SYN-003: a.jpg: no weights"]
    assert sum(ops["claims_by_status"].values()) == 4


def test_reset_demo_goes_back_to_the_four_synthetic_claims(loaded, monkeypatch):
    """A policy and a contract added by hand are gone; the 4 claims, 4 policies and version 1 are back, and the
    agents are started on them.
    """
    import vericlaim.admin_api as admin_api

    started = []
    monkeypatch.setattr(admin_api, "run_agents_on_every_claim", lambda: started.append(True))
    loaded.post("/admin/policies", json=_new_policy(), headers=ADMIN)
    loaded.post("/admin/contracts", files={"file": ("v2.md", NEW_CONTRACT)}, headers=ADMIN)

    assert loaded.post("/admin/reset-demo", headers=staff_headers(loaded, "handler")).status_code == 403
    assert loaded.post("/admin/reset-demo", headers=ADMIN).status_code == 202
    assert [r[0] for r in query("select claim_id from claims order by claim_id")] == [
        "CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"]
    assert query("select count(*) from policies") == [(4,)]
    assert query("select version from contract_versions") == [(1,)]
    assert started == [True]
