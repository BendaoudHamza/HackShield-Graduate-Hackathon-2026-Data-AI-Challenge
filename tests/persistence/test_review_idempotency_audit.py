"""Document-request idempotency, real fraud signals in the review queue, and the
audit trail (real MongoDB, throwaway database dropped at the end)."""
from __future__ import annotations

import asyncio
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pymongo import MongoClient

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
def env(tmp_path, monkeypatch):
    name = f"deepvision_idem_test_{uuid.uuid4().hex}"
    settings = MongoSettings(MONGODB_URI="mongodb://localhost:27017", MONGODB_DB=name, server_selection_timeout_ms=3000)
    monkeypatch.setenv("REVIEW_API_TOKEN", TOKEN)
    mongo = MongoClient("mongodb://localhost:27017")
    try:
        with TestClient(create_app(settings, upload_root=tmp_path / "uploads")) as client:
            yield client, mongo[name]
    finally:
        mongo.close()

        async def cleanup() -> None:
            manager = MongoDatabase(settings)
            await manager.connect()
            await manager.client.drop_database(name)
            await manager.close()

        asyncio.run(cleanup())


def _make_claim(client: TestClient, claim_id: str, form: dict, with_estimate: bool) -> dict:
    assert client.post("/api/v1/claims", json={"claim_id": claim_id, "domain": "auto", "form_data": form}).status_code == 202
    if with_estimate:
        for _ in range(2):  # the second, identical upload must not create a second attachment nor audit entry
            upload = client.post(
                f"/api/v1/claims/{claim_id}/attachments",
                content=ESTIMATE,
                headers={"x-filename": "repair-estimate.txt", "content-type": "application/octet-stream"},
            )
            assert upload.status_code == 201
    assert client.post(f"/api/v1/claims/{claim_id}/process").status_code == 202
    return client.get(f"/api/v1/claims/{claim_id}/decision").json()


def _request_docs(client: TestClient, claim_id: str, reason: str, documents: list[str]):
    return client.post(
        f"/api/v1/reviews/{claim_id}/request-documents",
        json={"reviewer_id": "reviewer-test", "reason": reason, "requested_documents": documents},
        headers=HEADERS,
    )


def _history(client: TestClient, claim_id: str) -> list[dict]:
    return [item for item in client.get("/api/v1/reviews/history", headers=HEADERS).json() if item["claim_id"] == claim_id]


# ---------------------------------------------------------------- P1 idempotency

def test_identical_document_requests_are_idempotent(env) -> None:
    client, db = env
    _make_claim(client, "CLM-IDEM-001", _form("POL-SYN-AUTO-001", "2026-11-17", 1850), with_estimate=False)

    first = _request_docs(client, "CLM-IDEM-001", "Photo nette requise", ["photo", "devis"])
    assert first.status_code == 200
    # same request, other spelling: case, spacing and document order are ignored
    again = _request_docs(client, "CLM-IDEM-001", "  photo NETTE   requise ", ["Devis", "photo"])
    assert again.status_code == 200
    assert again.json()["review_id"] == first.json()["review_id"]

    assert len(_history(client, "CLM-IDEM-001")) == 1
    assert db.reviews.count_documents({"claim_id": "CLM-IDEM-001", "status": "pending"}) == 1
    assert db.reviews.count_documents({"claim_id": "CLM-IDEM-001", "status": "completed"}) == 1
    assert db.audit_logs.count_documents({"claim_id": "CLM-IDEM-001", "action": "review.request_documents"}) == 1


def test_different_document_request_is_a_new_request(env) -> None:
    client, _ = env
    _make_claim(client, "CLM-IDEM-002", _form("POL-SYN-AUTO-001", "2026-11-17", 1850), with_estimate=False)

    first = _request_docs(client, "CLM-IDEM-002", "Photo nette requise", ["photo"])
    second = _request_docs(client, "CLM-IDEM-002", "Photo nette requise", ["photo", "facture"])
    assert first.status_code == second.status_code == 200
    assert first.json()["review_id"] != second.json()["review_id"]
    assert len(_history(client, "CLM-IDEM-002")) == 2
    # going back to the first request is again a new request (the queue now waits for the second one)
    third = _request_docs(client, "CLM-IDEM-002", "Photo nette requise", ["photo"])
    assert third.status_code == 200 and third.json()["review_id"] not in {first.json()["review_id"], second.json()["review_id"]}


def test_concurrent_identical_document_requests_write_once(env) -> None:
    client, db = env
    _make_claim(client, "CLM-IDEM-003", _form("POL-SYN-AUTO-001", "2026-11-17", 1850), with_estimate=False)

    with ThreadPoolExecutor(8) as pool:
        responses = list(pool.map(lambda _: _request_docs(client, "CLM-IDEM-003", "Devis requis", ["devis"]), range(8)))
    assert [r.status_code for r in responses] == [200] * 8
    assert len({r.json()["review_id"] for r in responses}) == 1
    assert len(_history(client, "CLM-IDEM-003")) == 1
    assert db.reviews.count_documents({"claim_id": "CLM-IDEM-003", "status": "pending"}) == 1
    assert db.reviews.count_documents({"claim_id": "CLM-IDEM-003", "status": "in_progress"}) == 0
    assert db.audit_logs.count_documents({"claim_id": "CLM-IDEM-003", "action": "review.request_documents"}) == 1


def test_concurrent_different_document_requests_never_duplicate(env) -> None:
    client, db = env
    _make_claim(client, "CLM-IDEM-004", _form("POL-SYN-AUTO-001", "2026-11-17", 1850), with_estimate=False)

    with ThreadPoolExecutor(6) as pool:
        responses = list(pool.map(lambda i: _request_docs(client, "CLM-IDEM-004", f"Pièce {i}", [f"piece-{i}"]), range(6)))
    statuses = [r.status_code for r in responses]
    assert set(statuses) <= {200, 409} and 200 in statuses
    accepted = {r.json()["review_id"] for r in responses if r.status_code == 200}
    assert len(_history(client, "CLM-IDEM-004")) == len(accepted)
    assert db.reviews.count_documents({"claim_id": "CLM-IDEM-004", "status": "pending"}) == 1
    assert db.reviews.count_documents({"claim_id": "CLM-IDEM-004", "status": "in_progress"}) == 0


def test_identical_request_after_decision_is_refused(env) -> None:
    client, _ = env
    decision = _make_claim(client, "CLM-IDEM-005", _form("POL-SYN-AUTO-001", "2026-11-17", 1850), with_estimate=False)
    assert _request_docs(client, "CLM-IDEM-005", "Devis requis", ["devis"]).status_code == 200
    final = {**decision, "decision": "not_covered", "route": "automatic", "needs_human_review": False, "eligible_amount_eur": None}
    decided = client.post("/api/v1/reviews/CLM-IDEM-005/decision", json={"reviewer_id": "reviewer-test", "reason": "Pièces non fournies", "decision": final}, headers=HEADERS)
    assert decided.status_code == 200
    assert _request_docs(client, "CLM-IDEM-005", "Devis requis", ["devis"]).status_code == 409


# ---------------------------------------------------------------- P2 fraud signals

def test_review_queue_exposes_real_fraud_signals(env) -> None:
    client, _ = env
    _make_claim(client, "CLM-FRAUD-001", _form("POL-SYN-AUTO-003", "2026-11-25", 9800), with_estimate=True)
    _make_claim(client, "CLM-UNK-001", _form("POL-SYN-AUTO-001", "2026-11-17", 1850), with_estimate=False)

    queue = {item["claim_id"]: item for item in client.get("/api/v1/reviews/pending", headers=HEADERS).json()}
    fraud = queue["CLM-FRAUD-001"]
    assert fraud["route"] == "fraud_review"
    assert {s["code"] for s in fraud["fraud_signals"]} == {"estimate_before_incident", "material_amount_mismatch"}
    assert all(s["evidence_ids"] and s["explanation"] for s in fraud["fraud_signals"])
    assessment = client.get("/api/v1/claims/CLM-FRAUD-001/fraud-assessment").json()
    assert fraud["fraud_signals"] == assessment["signals"]

    unknown = queue["CLM-UNK-001"]
    assert unknown["fraud_signals"] == []
    assert "Les preuves sont insuffisantes pour évaluer le risque de fraude." in unknown["reasons"]


# ---------------------------------------------------------------- P5 audit trail

def test_audit_trail_records_each_sensitive_action_once(env) -> None:
    client, db = env
    decision = _make_claim(client, "CLM-AUDIT-001", _form("POL-SYN-AUTO-003", "2026-11-25", 9800), with_estimate=True)
    assert _request_docs(client, "CLM-AUDIT-001", "Facture d'origine", ["facture"]).status_code == 200
    assert _request_docs(client, "CLM-AUDIT-001", "Facture d'origine", ["facture"]).status_code == 200  # replay
    final = {**decision, "decision": "not_covered", "route": "automatic", "needs_human_review": False, "eligible_amount_eur": None}
    decided = client.post("/api/v1/reviews/CLM-AUDIT-001/decision", json={"reviewer_id": "reviewer-test", "reason": "Contradictions confirmées", "decision": final}, headers=HEADERS)
    assert decided.status_code == 200
    assert client.post("/api/v1/reviews/CLM-AUDIT-001/decision", json={"reviewer_id": "reviewer-test", "reason": "double", "decision": final}, headers=HEADERS).status_code == 409

    actions = sorted(item["action"] for item in db.audit_logs.find({"claim_id": "CLM-AUDIT-001"}))
    assert actions == ["attachment.uploaded", "claim.created", "claim.processed", "review.decision", "review.request_documents"]
    assert db.audit_logs.count_documents({}) == len({item["audit_id"] for item in db.audit_logs.find()})
    assert "audit_id_unique" in {index["name"] for index in db.audit_logs.list_indexes()}

    entry = db.audit_logs.find_one({"action": "review.decision"})
    assert entry["actor"] == "reviewer-test"
    assert entry["details"]["review_id"] == decided.json()["review_id"]
    assert entry["details"]["decision_before"] == {"decision": "undetermined", "route": "fraud_review", "version": 1}
    assert entry["details"]["decision_after"] == {"decision": "not_covered", "route": "automatic", "version": 2}
    dumped = str(list(db.audit_logs.find()))
    assert TOKEN not in dumped and "x-review-token" not in dumped


def test_audit_read_route_is_protected_and_filtered(env) -> None:
    client, _ = env
    _make_claim(client, "CLM-AUDIT-002", _form("POL-SYN-AUTO-001", "2026-11-17", 1850), with_estimate=False)
    assert client.get("/api/v1/reviews/audit").status_code == 401
    assert client.get("/api/v1/reviews/audit", headers={"x-review-token": "wrong", "x-reviewer-id": "reviewer-test"}).status_code == 401
    assert client.get("/api/v1/reviews/audit?claim_id=bad id!", headers=HEADERS).status_code == 422
    entries = client.get("/api/v1/reviews/audit?claim_id=CLM-AUDIT-002", headers=HEADERS).json()
    assert [item["action"] for item in entries] == ["claim.processed", "claim.created"]
    assert set(entries[0]) == {"audit_id", "action", "actor", "claim_id", "details", "timestamp"}
