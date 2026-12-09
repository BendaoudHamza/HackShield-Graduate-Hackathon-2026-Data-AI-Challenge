import json
import os
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from claimshield.api import app
from claimshield.db import session


def test_liveness_and_contract():
    client = TestClient(app,headers={"Authorization":"Bearer local-regression-fixture"})
    assert client.get("/health").json() == {"status": "ok"}
    assert "/v1/evidence-stores" in client.get("/openapi.json").json()["paths"]


@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="requires a migrated test database")
def test_snapshot_http_roundtrip():
    engine = create_engine(os.environ["TEST_DATABASE_URL"])
    with engine.connect() as connection:
        transaction = connection.begin()

        def test_session():
            with Session(bind=connection, join_transaction_mode="create_savepoint") as db:
                yield db

        app.dependency_overrides[session] = test_session
        try:
            assert connection.scalar(text("SELECT '[1,0]'::vector <-> '[0,1]'::vector")) > 1
            body = json.loads((Path(__file__).resolve().parents[2] / "fixtures/evidence-store.json").read_text())
            body["claim_id"] = uuid4().hex
            client = TestClient(app,headers={"Authorization":"Bearer local-regression-fixture"})
            path = "/v1/evidence-stores"
            resource = f"{path}/{body['claim_id']}"
            assert client.get(resource).status_code == 404
            assert client.post(path, json=dict(body, raw_file="forbidden")).status_code == 422
            created = client.post(path, json=body)
            assert created.status_code == 201
            assert client.post(path, json=body).status_code == 200
            assert client.post(path, json=dict(body, evidences=[])).status_code == 409
            assert client.get(resource).json() == created.json()
        finally:
            app.dependency_overrides.pop(session)
            transaction.rollback()
    engine.dispose()
