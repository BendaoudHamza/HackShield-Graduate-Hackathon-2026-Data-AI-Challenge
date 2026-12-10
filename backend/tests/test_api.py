"""Postgres + API. Uses the vericlaim_test database; skipped when Postgres is not reachable."""

from __future__ import annotations

import json

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError

from conftest import DATASET, estimate_pdf, photo
from vericlaim.config import get_settings


def _test_db_ready() -> bool:
    """Create the vericlaim_test database if needed. Returns False when Postgres is not running, so these tests
    are skipped.
    """
    url = make_url(get_settings().database_url)
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as conn:
            if not conn.execute(text("select 1 from pg_database where datname = :n"), {"n": url.database}).scalar():
                conn.execute(text(f'create database "{url.database}"'))
        return True
    except OperationalError:
        return False
    finally:
        admin.dispose()


pytestmark = pytest.mark.skipif(not _test_db_ready(), reason="Postgres not reachable")


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """A test client for the API, on an empty test database, that saves uploaded files in a temporary folder.
    """
    from fastapi.testclient import TestClient

    from vericlaim.api import app
    from vericlaim.db import init_db

    monkeypatch.setattr(type(get_settings()), "uploads_dir", property(lambda self: tmp_path / "uploads"))
    init_db(reset=True)
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def loaded(client):
    """The same test client, with the synthetic dataset loaded in the database."""
    from vericlaim.db import new_session
    from vericlaim.store import load_dataset

    with new_session() as session:
        load_dataset(session, get_settings())
    return client


def _query(sql: str):
    """Run a SQL query on the test database and return all the rows."""
    from vericlaim.db import get_engine

    with get_engine().connect() as conn:
        return conn.execute(text(sql)).all()


def test_dataset_is_in_postgres_in_the_claims_json_shape(loaded):
    """Each claim read back from the claims_json view is the same as in claims.json (only the paths now start
    from the repo root).
    """
    rows = dict(_query("select claim_id, claim from claims_json order by claim_id"))
    for original in json.loads((DATASET / "claims.json").read_text()):
        stored = rows[original["claim_id"]]
        # Attachment paths are stored from the repo root: ../sample-claim/x -> data/sample-claim/x
        expected = dict(original, attachments=[p.replace("../", "data/") for p in original["attachments"]])
        assert stored == expected


def test_files_are_stored_in_postgres(loaded):
    """The 3 sample files are stored in attachment_files with their bytes."""
    rows = _query("select path, length(content), quality from attachment_files order by path")
    assert [r[0] for r in rows] == ["data/sample-claim/damage-front-bumper.svg",
                                    "data/sample-claim/damage-left-side.svg", "data/sample-claim/repair-estimate.txt"]
    assert all(r[1] > 0 and r[2] == "ok" for r in rows)


def test_policy_check(client):
    """Policy check: active and covered; a breakdown is not covered; an unknown policy is not found."""
    body = client.get("/policies/POL-SYN-AUTO-001", params={"incident_date": "2026-11-17",
                                                           "incident_type": "collision"}).json()
    assert body["found"] and body["active_on_incident_date"] and body["type_covered"]
    assert body["deductible_eur"] == 300
    breakdown = client.get("/policies/POL-SYN-AUTO-004", params={"incident_type": "mechanical_failure"}).json()
    assert breakdown["type_covered"] is False
    assert client.get("/policies/POL-NOPE").json()["found"] is False


def test_file_check(client):
    """Checking a PDF estimate reads its amount and date."""
    body = client.post("/files/check", files={"file": ("devis-garage.pdf", estimate_pdf(), "application/pdf")}).json()
    assert (body["doc_kind"], body["amount_eur"], body["note"]) == ("estimate", 1850.0,
                                                                     "Read: 1,850 EUR · dated 18 Nov 2026")


FORM = {"policy_id": "POL-SYN-AUTO-001", "incident_date": "2026-11-17", "incident_type": "collision",
        "incident_location": "Parking public, zone A",
        "description": "Choc latéral gauche lors d'une manœuvre de stationnement.", "estimated_amount_eur": "1850"}


def test_send_a_claim_from_the_portal(client):
    """A full claim sent like the portal does is stored, with its place and its 4 file paths."""
    response = client.post("/claims", data=FORM, files={
        "damage_closeup": ("IMG_2041.jpg", photo(), "image/jpeg"),
        "whole_car": ("IMG_2042.jpg", photo(), "image/jpeg"),
        "repair_estimate": ("devis-garage.pdf", estimate_pdf(), "application/pdf"),
        "voice_statement": ("statement.webm", b"\x1a\x45\xdf\xa3" + b"\x00" * 64, "audio/webm"),
    })
    assert response.status_code == 201
    body = response.json()
    assert (body["status"], body["error_state"], body["missing_documents"]) == ("received", None, [])
    claim_id = body["claim_id"]
    stored = _query(f"select claim from claims_json where claim_id = '{claim_id}'")[0][0]
    assert stored["incident"]["location"] == "Parking public, zone A"
    assert stored["attachments"] == [f"data/uploads/{claim_id}/damage_closeup.jpg",
                                     f"data/uploads/{claim_id}/whole_car.jpg",
                                     f"data/uploads/{claim_id}/repair_estimate.pdf",
                                     f"data/uploads/{claim_id}/voice_statement.webm"]
    assert client.get(f"/claims/{claim_id}").json()["claim_id"] == claim_id


def test_invalid_claim_is_stored_for_a_human(client):
    """A claim with no amount is stored for a person, and the field is named."""
    body = client.post("/claims", data={**FORM, "policy_id": "POL-NOPE", "estimated_amount_eur": ""}).json()
    assert (body["status"], body["error_state"]) == ("human_review", "invalid_input")
    assert {e["field"] for e in body["validation_errors"]} == {"estimated_amount_eur"}
    row = _query(f"select status, policy_id from claims where claim_id = '{body['claim_id']}'")[0]
    assert tuple(row) == ("human_review", "POL-NOPE")


def test_unknown_policy_goes_to_a_human(client):
    """A claim with an unknown policy goes to a person, and its missing documents are still listed."""
    body = client.post("/claims", data={**FORM, "policy_id": "POL-NOPE"}).json()
    assert body["error_state"] == "invalid_input"
    assert body["validation_errors"][0]["field"] == "policy_id"
    assert body["missing_documents"] == ["damage_photo", "repair_estimate"]
