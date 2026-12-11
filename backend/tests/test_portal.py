from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.main import app

SUBMISSION = {
    "policy_id": "POL-SYN-AUTO-001",
    "incident_type": "collision",
    "incident_date": "2026-11-17",
    "description": "Collision latérale lors d’une manœuvre.",
    "estimated_amount_eur": "1850",
}


def test_client_submission_agent_review_and_tracking(tmp_path, monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, get_settings, lambda: Settings(upload_dir=tmp_path))
    client = TestClient(app)
    content = b"Montant total TTC: 1850 EUR"
    response = client.post("/portal/claims", data=SUBMISSION, files={
        "attachments": ("devis.txt", content, "text/plain"),
    })
    assert response.status_code == 201, response.text
    receipt = response.json()
    claim_id = receipt["claim_id"]
    assert receipt["status"] == "in_review"
    assert "submission" not in receipt and "attachments" not in receipt
    assert client.get(f"/portal/claims/{claim_id.lower()}").json()["status"] == "in_review"

    with TestClient(app) as reopened:
        queue = reopened.get("/portal/reviews").json()
        assert queue[0]["attachments"][0]["category"] == "document"
        download = reopened.get(f"/portal/reviews/{claim_id}/attachments/1")
        assert download.content == content
        assert download.headers["content-disposition"].startswith("attachment")
        decision = {"decision": "covered", "reason": "La déclaration et le devis sont recevables."}
        assert reopened.post(f"/portal/reviews/{claim_id}/decision", json=decision).status_code == 200
        assert reopened.post(f"/portal/reviews/{claim_id}/decision", json=decision).status_code == 409
        tracking = reopened.get(f"/portal/claims/{claim_id}").json()
        assert tracking["status"] == "decided"
        assert tracking["reason"] == decision["reason"]


def test_upload_rejects_invalid_files_without_adding_a_review(tmp_path, monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, get_settings, lambda: Settings(upload_dir=tmp_path))
    client = TestClient(app)
    response = client.post("/portal/claims", data=SUBMISSION, files={
        "attachments": ("fake.pdf", b"not a PDF", "application/pdf"),
    })
    assert response.status_code == 422
    assert client.get("/portal/reviews").json() == []


def test_submission_without_attachments_is_accepted(tmp_path, monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, get_settings, lambda: Settings(upload_dir=tmp_path))
    response = TestClient(app).post("/portal/claims", data=SUBMISSION)
    assert response.status_code == 201
