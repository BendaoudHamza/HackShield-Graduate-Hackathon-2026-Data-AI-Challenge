"""Regression tests for the human-review write path (real MongoDB, throwaway database).

Covers the audit findings: double / concurrent submissions, decisions on claims
without a pending review, unknown claims, and decisions citing unknown evidence.
"""
from __future__ import annotations

import asyncio
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.api.main import create_app
from backend.persistence.client import MongoDatabase
from backend.persistence.config import MongoSettings

ESTIMATE = (Path(__file__).resolve().parents[2] / "data" / "sample-claim" / "repair-estimate.txt").read_bytes()
TOKEN = "test-review-token"
HEADERS = {"x-review-token": TOKEN, "x-reviewer-id": "reviewer-test"}


def _form(policy: str, incident_date: str, amount: float) -> dict:
    return {
        "policy_id": policy,
        "incident": {"date": incident_date, "type": "collision", "description": "Synthetic test claim."},
        "estimated_amount_eur": amount,
        "attachments": [],
        "reported_by": "policyholder",
    }


@pytest.fixture
def client(tmp_path, monkeypatch):
    name = f"deepvision_review_test_{uuid.uuid4().hex}"
    settings = MongoSettings(MONGODB_URI="mongodb://localhost:27017", MONGODB_DB=name, server_selection_timeout_ms=3000)
    monkeypatch.setenv("REVIEW_API_TOKEN", TOKEN)
    try:
        with TestClient(create_app(settings, upload_root=tmp_path / "uploads")) as test_client:
            yield test_client
    finally:
        async def cleanup() -> None:
            manager = MongoDatabase(settings)
            await manager.connect()
            await manager.client.drop_database(name)
            await manager.close()

        asyncio.run(cleanup())


def _make_claim(client: TestClient, claim_id: str, form: dict, with_estimate: bool) -> dict:
    assert client.post("/api/v1/claims", json={"claim_id": claim_id, "domain": "auto", "form_data": form}).status_code == 202
    if with_estimate:
        upload = client.post(
            f"/api/v1/claims/{claim_id}/attachments",
            content=ESTIMATE,
            headers={"x-filename": "repair-estimate.txt", "content-type": "application/octet-stream"},
        )
        assert upload.status_code == 201
    assert client.post(f"/api/v1/claims/{claim_id}/process").status_code == 202
    return client.get(f"/api/v1/claims/{claim_id}/decision").json()


def _final(decision: dict) -> dict:
    return {**decision, "decision": "not_covered", "route": "automatic", "needs_human_review": False, "eligible_amount_eur": None}


def _decide(client: TestClient, claim_id: str, decision: dict, reason: str = "Décision du gestionnaire (test)"):
    return client.post(
        f"/api/v1/reviews/{claim_id}/decision",
        json={"reviewer_id": "reviewer-test", "reason": reason, "decision": decision},
        headers=HEADERS,
    )


def _pending(client: TestClient) -> list[dict]:
    response = client.get("/api/v1/reviews/pending", headers=HEADERS)
    assert response.status_code == 200
    return response.json()


def test_human_decision_is_accepted_once_then_refused(client) -> None:
    decision = _make_claim(client, "CLM-REV-001", _form("POL-SYN-AUTO-001", "2026-11-17", 1850), with_estimate=False)
    assert decision["route"] == "human_review"

    first = _decide(client, "CLM-REV-001", _final(decision))
    assert first.status_code == 200
    assert first.json()["reviewer_id"] == "reviewer-test"
    assert client.get("/api/v1/claims/CLM-REV-001/status").json()["state"] == "completed"
    assert all(item["claim_id"] != "CLM-REV-001" for item in _pending(client))

    second = _decide(client, "CLM-REV-001", _final(decision), reason="double clic")
    assert second.status_code == 409
    history = client.get("/api/v1/reviews/history", headers=HEADERS).json()
    assert [item["claim_id"] for item in history].count("CLM-REV-001") == 1


def test_concurrent_human_decisions_accept_exactly_one(client) -> None:
    decision = _make_claim(client, "CLM-REV-002", _form("POL-SYN-AUTO-001", "2026-11-17", 1850), with_estimate=False)
    with ThreadPoolExecutor(6) as pool:
        statuses = sorted(pool.map(lambda i: _decide(client, "CLM-REV-002", _final(decision), reason=f"parallel {i}").status_code, range(6)))
    assert statuses == [200, 409, 409, 409, 409, 409]
    history = client.get("/api/v1/reviews/history", headers=HEADERS).json()
    assert [item["claim_id"] for item in history].count("CLM-REV-002") == 1


def test_recorded_automatic_decision_cannot_be_overridden(client) -> None:
    decision = _make_claim(client, "CLM-REV-003", _form("POL-SYN-AUTO-001", "2026-11-17", 1850), with_estimate=True)
    assert (decision["decision"], decision["route"]) == ("covered", "automatic")

    response = _decide(client, "CLM-REV-003", _final(decision))
    assert response.status_code == 409
    documents = client.post(
        "/api/v1/reviews/CLM-REV-003/request-documents",
        json={"reviewer_id": "reviewer-test", "reason": "x", "requested_documents": ["devis"]},
        headers=HEADERS,
    )
    assert documents.status_code == 409
    assert client.get("/api/v1/claims/CLM-REV-003/decision").json()["decision"] == "covered"
    assert _pending(client) == []


def test_unknown_claim_and_unknown_citations_are_refused(client) -> None:
    decision = _make_claim(client, "CLM-REV-004", _form("POL-SYN-AUTO-001", "2026-11-17", 1850), with_estimate=False)

    unknown_claim = client.post(
        "/api/v1/reviews/CLM-NOPE-999/request-documents",
        json={"reviewer_id": "reviewer-test", "reason": "x", "requested_documents": ["devis"]},
        headers=HEADERS,
    )
    assert unknown_claim.status_code == 404
    assert _decide(client, "CLM-NOPE-999", {**_final(decision), "claim_id": "CLM-NOPE-999"}).status_code == 404

    forged = {**decision, "decision": "covered", "route": "automatic", "needs_human_review": False, "eligible_amount_eur": 99999.0, "citations": ["ev-does-not-exist"]}
    response = _decide(client, "CLM-REV-004", forged)
    assert response.status_code == 422
    assert "ev-does-not-exist" in response.json()["detail"]
    # the refused decision left the claim untouched and still queued
    assert client.get("/api/v1/claims/CLM-REV-004/decision").json()["decision"] == "undetermined"
    assert [item["claim_id"] for item in _pending(client)] == ["CLM-REV-004"]
    assert client.get("/api/v1/reviews/history", headers=HEADERS).json() == []


def test_request_documents_keeps_claim_queued_on_its_route(client) -> None:
    decision = _make_claim(client, "CLM-REV-005", _form("POL-SYN-AUTO-003", "2026-11-25", 9800), with_estimate=True)
    assert decision["route"] == "fraud_review"

    body = {"reviewer_id": "reviewer-test", "reason": "Facture d'origine requise", "requested_documents": ["facture"]}
    first = client.post("/api/v1/reviews/CLM-REV-005/request-documents", json=body, headers=HEADERS)
    assert first.status_code == 200
    second = client.post("/api/v1/reviews/CLM-REV-005/request-documents", json=body, headers=HEADERS)
    assert second.status_code == 200

    queued = [item for item in _pending(client) if item["claim_id"] == "CLM-REV-005"]
    assert len(queued) == 1
    assert queued[0]["route"] == "fraud_review"
    assert queued[0]["reasons"] == ["Facture d'origine requise"]
    # the claim can still be decided afterwards, exactly once
    assert _decide(client, "CLM-REV-005", _final(decision)).status_code == 200
    assert _decide(client, "CLM-REV-005", _final(decision)).status_code == 409


def test_non_final_human_decision_keeps_claim_in_queue(client) -> None:
    decision = _make_claim(client, "CLM-REV-006", _form("POL-SYN-AUTO-001", "2026-11-17", 1850), with_estimate=False)
    assert decision["route"] == "human_review"

    kept = _decide(client, "CLM-REV-006", decision, reason="Contre-expertise nécessaire")
    assert kept.status_code == 200
    assert client.get("/api/v1/claims/CLM-REV-006/status").json()["state"] == "needs_human_review"
    queued = [item for item in _pending(client) if item["claim_id"] == "CLM-REV-006"]
    assert len(queued) == 1
    assert queued[0]["route"] == "human_review"
    assert queued[0]["reasons"][0] == "Contre-expertise nécessaire"
    # still decidable afterwards, exactly once
    assert _decide(client, "CLM-REV-006", _final(decision)).status_code == 200
    assert _pending(client) == []
    assert client.get("/api/v1/claims/CLM-REV-006/status").json()["state"] == "completed"
