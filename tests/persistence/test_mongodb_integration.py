from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone

import pytest
import pytest_asyncio
from fastapi.testclient import TestClient
from pymongo.errors import DuplicateKeyError

from backend.api.main import create_app
from backend.core.synthetic_pipeline import run_official_cases
from backend.evidence.models import AgentEvent, AgentEventType, ReviewAction, ReviewRecord
from backend.persistence.client import COLLECTIONS, MongoDatabase
from backend.persistence.config import MongoSettings
from backend.persistence.repositories import OptimisticLockError
from backend.services.persistence import PersistenceService


@pytest_asyncio.fixture
async def mongo():
    name = f"deepvision_test_{uuid.uuid4().hex}"
    manager = MongoDatabase(MongoSettings(MONGODB_URI="mongodb://localhost:27017", MONGODB_DB=name, server_selection_timeout_ms=3000))
    await manager.connect()
    try:
        yield manager
    finally:
        await manager.client.drop_database(name)
        await manager.close()


@pytest.mark.asyncio
async def test_connection_collections_and_indexes(mongo) -> None:
    assert (await mongo.client.admin.command("ping"))["ok"] == 1.0
    names = set(await mongo.db.list_collection_names())
    assert set(COLLECTIONS) <= names
    index_cursor = await mongo.db.claims.list_indexes()
    claim_indexes = [item async for item in index_cursor]
    assert any(item.get("unique") and item["key"] == {"claim_id": 1} for item in claim_indexes)


@pytest.mark.asyncio
async def test_crud_unique_index_and_concurrency(mongo) -> None:
    service = PersistenceService(mongo.db)
    created = await service.create_claim("CLM-CRUD-001", "auto", {"test": True})
    assert created["version"] == 1 and "_id" not in created
    with pytest.raises(DuplicateKeyError):
        await service.create_claim("CLM-CRUD-001", "auto", {})
    results = await asyncio.gather(
        service.claims.update("CLM-CRUD-001", {"status": "processing"}, 1),
        service.claims.update("CLM-CRUD-001", {"status": "cancelled"}, 1),
        return_exceptions=True,
    )
    assert sum(isinstance(item, OptimisticLockError) for item in results) == 1


@pytest.mark.asyncio
async def test_persistence_after_client_restart(mongo) -> None:
    await PersistenceService(mongo.db).create_claim("CLM-RESTART-001", "auto", {})
    settings = mongo.settings
    await mongo.close()
    restarted = MongoDatabase(settings)
    await restarted.connect()
    mongo.client, mongo.db = restarted.client, restarted.db
    assert (await PersistenceService(mongo.db).claims.get("CLM-RESTART-001"))["claim_id"] == "CLM-RESTART-001"


@pytest.mark.asyncio
async def test_review_traceability_and_official_cases(mongo) -> None:
    service = PersistenceService(mongo.db)
    review = ReviewRecord(review_id="rev-integration-001", claim_id="CLM-SYN-002", reviewer_id="reviewer-test", action=ReviewAction.REQUEST_DOCUMENTS, reason="Missing estimate", requested_documents=["repair_estimate"])
    queued = await service.queue_review(review)
    assert queued["status"] == "pending"
    completed = await service.complete_review(review.review_id, queued["version"])
    assert completed["status"] == "completed"
    event = AgentEvent(event_id="evt-integration-001", run_id="run-integration-001", claim_id="CLM-SYN-001", agent_name="form", event_type=AgentEventType.COMPLETED, evidence_ids=["ev-form-incident-date"])
    await service.append_event(event)
    assert (await mongo.db.agent_events.count_documents({"run_id": event.run_id})) == 1
    for store, decision in run_official_cases().values():
        await service.save_evidence_store(store)
        await service.append_decision(decision)
    assert await mongo.db.evidence_stores.count_documents({}) == 4
    assert await mongo.db.decisions.count_documents({}) == 4
    raw = await mongo.db.evidence_stores.find_one({"claim_id": "CLM-SYN-001"})
    assert "attachments" not in raw and "path" not in raw


def test_fastapi_claim_endpoints_with_real_mongodb() -> None:
    name = f"deepvision_api_test_{uuid.uuid4().hex}"
    settings = MongoSettings(MONGODB_URI="mongodb://localhost:27017", MONGODB_DB=name, server_selection_timeout_ms=3000)
    with TestClient(create_app(settings)) as client:
        response = client.post("/api/v1/claims", json={"claim_id": "CLM-API-001", "domain": "auto", "form_data": {"incident_type": "collision"}})
        assert response.status_code == 202
        assert client.get("/api/v1/claims/CLM-API-001").status_code == 200
        assert client.get("/api/v1/claims/CLM-API-001/status").json()["state"] == "created"
        assert len(client.get("/api/v1/claims").json()) == 1
    async def cleanup() -> None:
        manager = MongoDatabase(settings)
        await manager.connect()
        await manager.client.drop_database(name)
        await manager.close()
    asyncio.run(cleanup())


def test_fastapi_processes_claim_through_langgraph_and_firewall() -> None:
    name = f"deepvision_pipeline_test_{uuid.uuid4().hex}"
    settings = MongoSettings(MONGODB_URI="mongodb://localhost:27017", MONGODB_DB=name, server_selection_timeout_ms=3000)
    form_data = {
        "policy_id": "POL-SYN-AUTO-001",
        "incident": {"date": "2026-11-17", "type": "collision", "description": "Lateral impact while parking."},
        "estimated_amount_eur": 1850,
        "attachments": ["../sample-claim/damage-left-side.svg", "../sample-claim/repair-estimate.txt"],
        "reported_by": "policyholder",
    }
    with TestClient(create_app(settings)) as client:
        created = client.post("/api/v1/claims", json={"claim_id": "CLM-PIPELINE-001", "domain": "auto", "form_data": form_data})
        assert created.status_code == 202
        processed = client.post("/api/v1/claims/CLM-PIPELINE-001/process")
        assert processed.status_code == 202
        assert processed.json()["state"] == "completed"
        assert client.get("/api/v1/claims/CLM-PIPELINE-001/evidence").status_code == 200
        assert len(client.get("/api/v1/claims/CLM-PIPELINE-001/events").json()) == 2
        assert len(client.get("/api/v1/claims/CLM-PIPELINE-001/results").json()) == 1
        assert len(client.get("/api/v1/claims/CLM-PIPELINE-001/relations").json()) == 1
        assert client.get("/api/v1/claims/CLM-PIPELINE-001/letter").status_code == 200
        assert len(client.get("/api/v1/claims/CLM-PIPELINE-001/clauses").json()) == 2
        assert len(client.get("/api/v1/claims/CLM-PIPELINE-001/history").json()) == 2
        decision = client.get("/api/v1/claims/CLM-PIPELINE-001/decision")
        assert decision.status_code == 200
        assert decision.json()["decision"] == "covered"
        assert {"C-01", "C-05"} <= set(decision.json()["citations"])
    async def cleanup() -> None:
        manager = MongoDatabase(settings)
        await manager.connect()
        await manager.client.drop_database(name)
        await manager.close()
    asyncio.run(cleanup())


def test_secure_upload_artifacts_and_protected_review_queue(tmp_path, monkeypatch) -> None:
    name = f"deepvision_frontend_test_{uuid.uuid4().hex}"
    settings = MongoSettings(MONGODB_URI="mongodb://localhost:27017", MONGODB_DB=name, server_selection_timeout_ms=3000)
    monkeypatch.setenv("REVIEW_API_TOKEN", "test-review-token")
    form_data = {
        "policy_id": "POL-SYN-AUTO-001",
        "incident": {"date": "2026-11-17", "type": "collision", "description": "Missing estimate."},
        "estimated_amount_eur": 1850,
        "attachments": [],
        "reported_by": "policyholder",
    }
    headers = {"x-review-token": "test-review-token", "x-reviewer-id": "reviewer-test"}
    with TestClient(create_app(settings, upload_root=tmp_path / "uploads")) as client:
        assert client.post("/api/v1/claims", json={"claim_id": "CLM-FRONTEND-001", "domain": "auto", "form_data": form_data}).status_code == 202
        assert client.post(
            "/api/v1/claims/CLM-FRONTEND-001/attachments",
            content=b'<svg onload="alert(1)"></svg>',
            headers={"x-filename": "damage.svg", "content-type": "application/octet-stream"},
        ).status_code == 415
        assert client.post(
            "/api/v1/claims/CLM-FRONTEND-001/attachments",
            content=b"MZ",
            headers={"x-filename": "../../evil.exe", "content-type": "application/octet-stream"},
        ).status_code == 400
        upload = client.post(
            "/api/v1/claims/CLM-FRONTEND-001/attachments",
            content=b"Montant total TTC: 1850\n",
            headers={"x-filename": "estimate.txt", "content-type": "application/octet-stream"},
        )
        assert upload.status_code == 201
        assert len(client.get("/api/v1/claims/CLM-FRONTEND-001/artifacts").json()) == 1
        processed = client.post("/api/v1/claims/CLM-FRONTEND-001/process")
        assert processed.status_code == 202
        assert processed.json()["state"] == "needs_human_review"
        assessment = client.get("/api/v1/claims/CLM-FRONTEND-001/fraud-assessment")
        assert assessment.status_code == 200
        assert assessment.json()["risk_level"] == "unknown"
        assert assessment.json()["score"] is None
        assert assessment.json()["reason"]
        assert client.get("/api/v1/reviews/pending").status_code == 401
        pending = client.get("/api/v1/reviews/pending", headers=headers)
        assert pending.status_code == 200
        assert pending.json()[0]["claim_id"] == "CLM-FRONTEND-001"

    async def cleanup() -> None:
        manager = MongoDatabase(settings)
        await manager.connect()
        await manager.client.drop_database(name)
        await manager.close()
    asyncio.run(cleanup())
