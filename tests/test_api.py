"""API endpoint tests for VeriClaim FastAPI backend."""

from __future__ import annotations

import sys
import pytest
from io import BytesIO
from pathlib import Path

from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend import main

client = TestClient(main.app)


@pytest.fixture(autouse=True)
def isolated_review_storage(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "QUEUE_FILE", tmp_path / "queue.sqlite3")
    monkeypatch.setattr(main, "REVIEWS_FILE", tmp_path / "reviews.json")


def test_review_queue_handoff():
    response = client.post("/api/analyze-case", json={"case_id": "CLM-SYN-003", "offline": True})
    assert response.status_code == 200
    assert "ev-contract-c-04" in response.json()["decision"]["evidence_ids"]
    queue = client.get("/api/review-queue").json()
    assert [item["decision"]["claim_id"] for item in queue] == ["CLM-SYN-003"]
    assert client.post("/api/human-review", json={"claim_id": "CLM-SYN-003", "action": "refer"}).status_code == 200
    assert client.get("/api/review-queue").json() == []


def test_upload_estimate_pdf():
    writer = PdfWriter()
    page = writer.add_blank_page(width=320, height=180)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                             NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
    content = DecodedStreamObject()
    content.set_data(b"BT /F1 12 Tf 10 80 Td (Total TTC: 1850 EUR) Tj ET")
    page.replace_contents(content)
    pdf = BytesIO()
    writer.write(pdf)
    fields = dict(claim_id="PDF-DEMO", incident_date="2026-11-17", incident_type="collision",
                  description="Choc lateral", coverage="collision_damage", deductible_eur="300", offline="true")
    res = client.post("/api/analyze-upload", data=fields, files={"document": ("estimate.pdf", pdf.getvalue(), "application/pdf")})
    assert res.status_code == 200
    body = res.json()
    assert body["decision"]["eligible_amount_eur"] == 1550
    assert body["decision"]["route"] == "automatic" and body["citations_valid"]


def test_upload_requires_claim_facts():
    assert client.post("/api/analyze-upload", data={"offline": "true"}).status_code == 422


def test_api_health() -> None:
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"


def test_api_list_cases() -> None:
    res = client.get("/api/cases")
    assert res.status_code == 200
    ids = [c["id"] for c in res.json()]
    assert "CLM-DEMO-001" in ids
    assert "CLM-SYN-001" in ids
    assert "CLM-SYN-004" in ids


def test_api_analyze_case_offline() -> None:
    res = client.post(
        "/api/analyze-case",
        json={"case_id": "CLM-SYN-001", "simulate_missing_file": False, "offline": True},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["decision"]["decision"] == "covered"
    assert body["decision"]["eligible_amount_eur"] == 1550.0
    assert body["citations_valid"] is True


def test_api_analyze_case_missing_perturbation() -> None:
    res = client.post(
        "/api/analyze-case",
        json={"case_id": "CLM-SYN-001", "simulate_missing_file": True, "offline": True},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["decision"]["needs_human_review"] is True
    assert body["decision"]["route"] == "human_review"


def test_review_revision_and_reanalysis():
    request = {"case_id": "CLM-SYN-001", "offline": True, "simulate_missing_file": True}
    first = client.post("/api/analyze-case", json=request).json()
    current = client.post("/api/analyze-case", json=request).json()
    review = {"claim_id": request["case_id"], "action": "approve", "note": "Pieces verifiees.", "revision": first["revision"]}
    assert client.post("/api/human-review", json=review).status_code == 409
    review["revision"] = current["revision"]
    assert client.post("/api/human-review", json={**review, "note": ""}).status_code == 422
    assert client.post("/api/human-review", json=review).status_code == 200
    saved = client.get("/api/human-reviews").json()
    assert len(saved) == 1 and saved[0]["original_decision"]["eligible_amount_eur"] is None
    assert client.post("/api/human-review", json=review).status_code == 409
    client.post("/api/analyze-case", json=request).raise_for_status()
    client.post("/api/analyze-case", json={**request, "simulate_missing_file": False}).raise_for_status()
    assert client.get("/api/review-queue").json() == []


def test_upload_without_image_marks_missing_and_returns_comparison():
    fields = dict(claim_id="CLM-2026-A1B2", incident_date="2026-11-17", incident_type="collision",
                  description="Choc lateral", estimated_amount_eur="1850",
                  coverage="collision_damage", deductible_eur="300", offline="true")
    res = client.post("/api/analyze-upload", data=fields)
    assert res.status_code == 200
    body = res.json()
    assert body["decision"]["status"] == "MISSING_DOCUMENT"
    assert body["comparison"]["image_missing"] is True
    assert body["comparison"]["images"] == []
    assert any(ev["evidence_id"] == "ev-missing-image" for ev in body["evidence_store"]["evidences"])


def test_distinct_claim_ids_preserve_review_queue():
    for cid in ("CLM-2026-11AA", "CLM-2026-22BB"):
        res = client.post("/api/analyze-upload", data={
            "claim_id": cid, "incident_date": "2026-11-17", "incident_type": "collision",
            "description": "Choc avant", "coverage": "collision_damage", "deductible_eur": "300", "offline": "true",
        })
        assert res.status_code == 200
    queue_ids = [item["decision"]["claim_id"] for item in client.get("/api/review-queue").json()]
    assert queue_ids == ["CLM-2026-11AA", "CLM-2026-22BB"]


def test_case_attachment_preview_endpoint():
    ok = client.get("/api/case-attachment/CLM-SYN-001/damage-left-side.svg")
    assert ok.status_code == 200
    assert "image/svg+xml" in ok.headers["content-type"]
    assert client.get("/api/case-attachment/CLM-SYN-001/nonexistent.svg").status_code == 404
    assert client.get("/api/case-attachment/UNKNOWN/damage-left-side.svg").status_code == 404


def test_upload_with_audio_transcript_cross_checks():
    fields = dict(claim_id="CLM-2026-AUD1", incident_date="2026-11-17", incident_type="collision",
                  description="Choc lateral sur la portiere", estimated_amount_eur="1850",
                  coverage="collision_damage", deductible_eur="300", offline="true")
    quote = b"Montant total TTC: 1850 EUR\nDate du devis: 2026-11-18\nZone: portiere avant gauche\n"
    audio_vtt = b"WEBVTT\n\n00:00:00.000 --> 00:00:03.000\nPanne mecanique moteur sans collision.\n"
    res = client.post(
        "/api/analyze-upload",
        data=fields,
        files={
            "document": ("devis.txt", quote, "text/plain"),
            "audio": ("declaration.vtt", audio_vtt, "text/vtt"),
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["decision"]["route"] == "fraud_review"
    assert any(ev["source_type"] == "audio" for ev in body["evidence_store"]["evidences"])
    assert any(row["field"] == "audio" and row["status"] == "conflict" for row in body["comparison"]["rows"])


def test_collision_form_requires_real_photo_even_with_complete_quote():
    fields = dict(claim_id="FORM-PHOTO", incident_date="2026-11-17", incident_type="collision",
                  description="Choc lateral", estimated_amount_eur="1850", coverage="collision_damage",
                  deductible_eur="300", offline="true", require_image="true")
    sample = ROOT / "data" / "sample-claim"
    files = {"document": ("quote.txt", (sample / "repair-estimate.txt").read_bytes(), "text/plain")}
    missing = client.post("/api/analyze-upload", data=fields, files=files).json()
    assert missing["decision"]["status"] == "MISSING_DOCUMENT"
    assert missing["decision"]["eligible_amount_eur"] is None
    assert missing["comparison"]["images"] == []
    files["image"] = ("damage.svg", (sample / "damage-left-side.svg").read_bytes(), "image/svg+xml")
    complete = client.post("/api/analyze-upload", data=fields, files=files).json()
    assert complete["decision"]["eligible_amount_eur"] == 1550
    assert len(complete["comparison"]["images"]) == 1
