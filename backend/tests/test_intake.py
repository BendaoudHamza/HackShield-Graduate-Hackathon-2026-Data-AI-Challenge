import json
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from claimshield import http, intake
from claimshield.api import app
from claimshield.db import Attachment, load_attachment, session

ROOT = Path(__file__).resolve().parents[2]


def test_intake_and_evidence(intake_db):
    client, connection = intake_db
    base = "/api/v1/claims"
    body = json.loads((ROOT / "fixtures/phase1-store.json").read_text())
    claim_id = body["claim_id"] = uuid4().hex
    path = f"{base}/{claim_id}"
    assert client.get(path + "/evidence").json()["detail"] == "claim_missing"
    claim = {"claim_id": claim_id, "domain": "auto"}
    assert client.post(base, json=claim).json() == claim
    assert client.post(base, json=claim).status_code == 200
    assert client.get(path + "/evidence").json()["detail"] == "evidence_pending"
    part = ("files", ("claim.json", b'{"demo":true}', "application/json"))
    uploaded = client.post(path + "/attachments", files=[part, ("files", ("estimate.txt", b"EUR 820", "text/plain"))])
    assert uploaded.status_code == 201
    files = uploaded.json()
    assert [f["source_type"] for f in files] == ["form", "pdf"]
    with Session(connection) as db:
        assert load_attachment(db, claim_id, files[0]["asset_id"]) == b'{"demo":true}'
        with pytest.raises(LookupError, match="missing_document"):
            load_attachment(db, "other", files[0]["asset_id"])
    assert client.post("/v1/evidence-stores", json=body).status_code == 201
    evidence = client.get(path + "/evidence")
    assert evidence.status_code == 200
    assert evidence.json()["evidences"] == body["evidences"]
    assert "attachments" not in evidence.json()


def test_upload_errors_are_atomic(intake_db, monkeypatch):
    client, connection = intake_db
    created = client.post("/api/v1/claims", json={})
    assert created.status_code == 201
    claim_id = created.json()["claim_id"]
    url = f"/api/v1/claims/{claim_id}/attachments"
    monkeypatch.setattr(intake, "MAX_FILE_BYTES", 8)
    valid = ("files", ("a.txt", b"1", "text/plain"))
    for part, status in [
        (("empty.txt", b"", "text/plain"), 422),
        (("large.txt", b"123456789", "text/plain"), 413),
        (("test.bin", b"x", "application/octet-stream"), 415),
        (("../a.txt", b"x", "text/plain"), 422),
    ]:
        assert client.post(url, files=[valid, ("files", part)]).status_code == status
    assert connection.scalar(select(Attachment.asset_id).where(Attachment.claim_id == claim_id)) is None
    assert client.post("/api/v1/claims/missing/attachments", files=[valid]).status_code == 404


def test_body_limit_and_private_validation_errors(monkeypatch):
    client = TestClient(app,headers={"Authorization":"Bearer local-regression-fixture"})
    monkeypatch.setattr(http, "MAX_REQUEST_BYTES", 4)
    assert client.post("/api/v1/claims", content=b"longer").status_code == 413
    monkeypatch.setattr(http, "MAX_REQUEST_BYTES", 2048)
    monkeypatch.setitem(app.dependency_overrides, session, lambda: None)
    # Validation does not echo the supplied field value.
    response = client.post("/api/v1/claims", json={"domain": "private-value"})
    assert response.status_code == 422
    assert "private-value" not in response.text


def test_database_unavailable_is_sanitized(monkeypatch):
    from sqlalchemy.exc import OperationalError

    def offline():
        raise OperationalError("private statement", None, RuntimeError("private error"))

    monkeypatch.setitem(app.dependency_overrides, session, offline)
    response = TestClient(app,headers={"Authorization":"Bearer local-regression-fixture"}).get("/api/v1/claims/absent/evidence")
    assert response.status_code == 503
    assert response.json() == {"detail": "storage_unavailable"}
