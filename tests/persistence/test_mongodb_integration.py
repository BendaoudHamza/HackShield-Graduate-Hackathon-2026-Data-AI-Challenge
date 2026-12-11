from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone
from pathlib import Path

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


SPECIALIST_AGENTS = {"audio", "document", "form", "vision"}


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
        events = client.get("/api/v1/claims/CLM-PIPELINE-001/events").json()
        assert {item["agent_name"] for item in events} >= {"coordinator", *SPECIALIST_AGENTS}
        for agent_name in SPECIALIST_AGENTS:
            types = {item["event_type"] for item in events if item["agent_name"] == agent_name}
            assert {"pending", "started"} <= types
            assert types & {"completed", "failed", "skipped"}
        results = client.get("/api/v1/claims/CLM-PIPELINE-001/results").json()
        results_by_agent = {item["agent_name"]: item for item in results}
        assert set(results_by_agent) == SPECIALIST_AGENTS
        assert results_by_agent["audio"]["status"] == "skipped"
        assert results_by_agent["audio"]["evidences"] == []
        audio_events = {item["event_type"] for item in events if item["agent_name"] == "audio"}
        assert audio_events == {"pending", "started", "skipped"}
        relations = client.get("/api/v1/claims/CLM-PIPELINE-001/relations").json()
        assert len(relations) == 2
        amount_support = next(
            item
            for item in relations
            if item["source_id"] == "ev-pdf-estimate-amount"
        )
        assert amount_support["target_id"] == "C-05"
        assert amount_support["relation_type"] == "supports"
        assert client.get("/api/v1/claims/CLM-PIPELINE-001/letter").status_code == 200
        assert len(client.get("/api/v1/claims/CLM-PIPELINE-001/clauses").json()) == 2
        history = client.get("/api/v1/claims/CLM-PIPELINE-001/history").json()
        assert len(history) >= len(events)
        assert {item["agent_name"] for item in history} >= {"coordinator", *SPECIALIST_AGENTS}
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


def test_real_uploaded_image_and_estimate_drive_evidence_and_decision(tmp_path, monkeypatch) -> None:
    """The real path must use claim-owned uploads, never synthetic path references."""

    name = f"deepvision_real_e2e_test_{uuid.uuid4().hex}"
    settings = MongoSettings(MONGODB_URI="mongodb://localhost:27017", MONGODB_DB=name, server_selection_timeout_ms=3000)
    monkeypatch.setenv("DEEPVISION_AI_ENABLED", "false")
    form_data = {
        "policy_id": "POL-SYN-AUTO-001",
        "incident": {"date": "2026-11-17", "type": "collision", "description": "Choc latéral pendant le stationnement."},
        "estimated_amount_eur": 1850,
        "attachments": [],
        "reported_by": "policyholder",
    }
    root = Path(__file__).resolve().parents[2]
    svg = (root / "data" / "sample-claim" / "damage-left-side.svg").read_bytes()
    estimate = (root / "data" / "sample-claim" / "repair-estimate.txt").read_bytes()
    upload_root = tmp_path / "uploads"

    with TestClient(create_app(settings, upload_root=upload_root)) as client:
        assert client.post(
            "/api/v1/claims",
            json={"claim_id": "CLM-E2E-001", "domain": "auto", "form_data": form_data},
        ).status_code == 202
        image_upload = client.post(
            "/api/v1/claims/CLM-E2E-001/attachments",
            content=svg,
            headers={"x-filename": "damage-left-side.svg", "content-type": "application/octet-stream"},
        )
        assert image_upload.status_code == 201
        assert image_upload.json()["content_type"] == "image/png"
        assert client.post(
            "/api/v1/claims/CLM-E2E-001/attachments",
            content=estimate,
            headers={"x-filename": "repair-estimate.txt", "content-type": "application/octet-stream"},
        ).status_code == 201

        processed = client.post("/api/v1/claims/CLM-E2E-001/process")
        assert processed.status_code == 202
        assert processed.json()["state"] == "completed"
        evidence = client.get("/api/v1/claims/CLM-E2E-001/evidence").json()
        evidence_ids = {item["evidence_id"] for item in evidence["evidences"]}
        assert {"ev-pdf-estimate-amount", "ev-pdf-estimate-date"} <= evidence_ids
        assert any(item.startswith("ev-image-") for item in evidence_ids)
        decision = client.get("/api/v1/claims/CLM-E2E-001/decision").json()
        assert decision["decision"] == "covered"
        assert decision["route"] == "automatic"
        assert decision["eligible_amount_eur"] == 1550
        assert {"C-01", "C-05"} <= set(decision["citations"])
        assert client.get("/api/v1/claims/CLM-E2E-001/letter").status_code == 200
        assert len(client.get("/api/v1/claims/CLM-E2E-001/history").json()) >= 2
        results = client.get("/api/v1/claims/CLM-E2E-001/results").json()
        results_by_agent = {item["agent_name"]: item for item in results}
        assert set(results_by_agent) == SPECIALIST_AGENTS
        assert results_by_agent["audio"]["status"] == "skipped"
        assert results_by_agent["audio"]["evidences"] == []

    async def cleanup() -> None:
        manager = MongoDatabase(settings)
        await manager.connect()
        await manager.client.drop_database(name)
        await manager.close()
    asyncio.run(cleanup())


def test_audio_upload_runs_through_graph_and_persists_with_simulated_transcription(
    tmp_path, monkeypatch
) -> None:
    """Paid transcription is simulated; the complete persistence path is real."""

    from backend.multimodal.audio import agent as audio_agent
    from backend.multimodal.audio.transcribe import Segment, Transcript

    calls = 0

    def simulated_transcribe(path, filename, usage):
        nonlocal calls
        calls += 1
        usage.llm_calls += 1
        usage.model = "simulated-transcription-provider"
        text = (
            "L'accident a eu lieu le 17 novembre 2026. "
            "Le garage estime les réparations à 1850 euros."
        )
        return Transcript(
            text=text,
            model="simulated-transcription-provider",
            language_code="fr",
            duration_s=21.59,
            segments=[
                Segment(7.0, 12.4, "L'accident a eu lieu le 17 novembre 2026.", -0.2),
                Segment(17.0, 21.0, "Le garage estime les réparations à 1850 euros.", -0.2),
            ],
            timestamps=True,
        )

    monkeypatch.setattr(audio_agent, "transcribe", simulated_transcribe)
    monkeypatch.setenv("DEEPVISION_AI_ENABLED", "false")
    name = f"deepvision_audio_e2e_test_{uuid.uuid4().hex}"
    settings = MongoSettings(
        MONGODB_URI="mongodb://localhost:27017",
        MONGODB_DB=name,
        server_selection_timeout_ms=3000,
    )
    wav = (
        Path(__file__).resolve().parents[1]
        / "multimodal"
        / "fixtures"
        / "declaration-vocale-synthetique.wav"
    ).read_bytes()
    form_data = {
        "policy_id": "POL-SYN-AUTO-001",
        "incident": {
            "date": "2026-11-17",
            "type": "collision",
            "description": "Déclaration vocale.",
        },
        "estimated_amount_eur": 1850,
        "attachments": [],
        "reported_by": "policyholder",
    }

    with TestClient(create_app(settings, upload_root=tmp_path / "uploads")) as client:
        assert client.post(
            "/api/v1/claims",
            json={"claim_id": "CLM-AUDIO-E2E", "domain": "auto", "form_data": form_data},
        ).status_code == 202
        upload = client.post(
            "/api/v1/claims/CLM-AUDIO-E2E/attachments",
            content=wav,
            headers={
                "x-filename": "declaration-vocale-synthetique.wav",
                "content-type": "application/octet-stream",
            },
        )
        assert upload.status_code == 201
        assert upload.json()["media_type"] == "audio"
        assert client.post("/api/v1/claims/CLM-AUDIO-E2E/process").status_code == 202

        results = client.get("/api/v1/claims/CLM-AUDIO-E2E/results").json()
        audio = next(item for item in results if item["agent_name"] == "audio")
        assert audio["status"] == "success"
        audio_evidence_ids = {item["evidence_id"] for item in audio["evidences"]}
        assert {
            "ev-audio-declaration-vocale-synthetique-transcript",
            "ev-audio-declaration-vocale-synthetique-incident-date",
            "ev-audio-declaration-vocale-synthetique-amount",
        } <= audio_evidence_ids

        store = client.get("/api/v1/claims/CLM-AUDIO-E2E/evidence").json()
        assert audio_evidence_ids <= {
            item["evidence_id"] for item in store["evidences"]
        }
        events = client.get("/api/v1/claims/CLM-AUDIO-E2E/events").json()
        audio_events = [item for item in events if item["agent_name"] == "audio"]
        assert {item["event_type"] for item in audio_events} == {
            "pending",
            "started",
            "completed",
        }
        completed = next(
            item for item in audio_events if item["event_type"] == "completed"
        )
        assert set(completed["evidence_ids"]) == audio_evidence_ids
        assert calls == 1

    async def cleanup() -> None:
        manager = MongoDatabase(settings)
        await manager.connect()
        await manager.client.drop_database(name)
        await manager.close()

    asyncio.run(cleanup())
