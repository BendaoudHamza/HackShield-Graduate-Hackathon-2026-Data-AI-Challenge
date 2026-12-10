"""Integration tests connecting web/index.html French 360 UI and FastAPI endpoints."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vericlaim.api import app
from vericlaim.config import get_settings


def test_root_serves_connected_french_360_interface(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    get_settings.cache_clear()
    monkeypatch.setenv("VERICLAIM_OFFLINE_MODE", "true")
    settings = get_settings()
    settings.sqlite_path = tmp_path / "web_root.sqlite3"
    settings.telemetry_path = tmp_path / "web_root_tel.jsonl"

    client = TestClient(app)
    res = client.get("/")
    assert res.status_code == 200
    assert "text/html" in res.headers.get("content-type", "")
    html = res.text
    assert "VERICLAIM" in html
    assert "VeriClaim" in html
    assert 'id="car-canvas"' in html
    assert 'id="claim-submit-drawer"' in html
    assert 'id="human-review-panel"' in html
    assert 'id="audit-vision-gallery"' in html
    assert "/claims/upload" in html
    assert "/review/" in html

    ready = client.get("/health/ready")
    assert ready.status_code == 200
    body = ready.json()
    assert body["demo_web_ready"] is True
    assert body["fraud_review_threshold"] == 0.55
    assert body["vision_model_ready"] is True
    get_settings.cache_clear()


def test_upload_disambiguates_attachment_roles_and_sanitizes_traversal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    get_settings.cache_clear()
    monkeypatch.setenv("VERICLAIM_OFFLINE_MODE", "true")
    settings = get_settings()
    settings.sqlite_path = tmp_path / "web_upload.sqlite3"
    settings.telemetry_path = tmp_path / "web_upload_tel.jsonl"

    client = TestClient(app)
    val_dir = settings.vehide_dataset_dir / "validation" / "validation"
    sample_jpg = next(val_dir.glob("*.jpg"), None)
    if sample_jpg is None:
        img_bytes = (settings.sample_claim_path.parent / "damage-left-side.svg").read_bytes()
        img_name = "damage-left-side.svg"
        img_mime = "image/svg+xml"
    else:
        img_bytes = sample_jpg.read_bytes()
        img_name = sample_jpg.name
        img_mime = "image/jpeg"

    quote_bytes = (
        b"DEVIS GARAGE TEST\nZone: portiere avant gauche\n"
        b"Montant total TTC: 1850 EUR\nDate du devis: 2026-11-18\n"
    )
    audio_bytes = (
        b"Bonjour, collision le 2026-11-17 sur la portiere avant gauche, devis 1850 EUR."
    )

    # Deliberately mix two .txt attachments and include '../' path traversal in claim_json
    claim_payload = {
        "claim_id": "CLM-WEB-MIXED-TXT",
        "domain": "auto",
        "estimated_amount_eur": 1850,
        "incident": {
            "date": "2026-11-17",
            "type": "collision",
            "description": "Choc lateral gauche",
        },
        "policy": {
            "policy_id": "POL-WEB-001",
            "effective_from": "2026-01-01",
            "effective_to": "2026-12-31",
            "coverage": ["collision_damage", "glass"],
            "deductible_eur": 300,
        },
        "attachments": [
            {"path": img_name, "type": "image"},
            {"path": "../../etc/devis_atelier.txt", "type": "pdf"},
            {"path": "../secret/transcript_client.txt", "type": "audio"},
        ],
    }

    up_res = client.post(
        "/claims/upload",
        data={"claim_json": json.dumps(claim_payload)},
        files=[
            ("files", (img_name, img_bytes, img_mime)),
            ("files", ("devis_atelier.txt", quote_bytes, "text/plain")),
            ("files", ("transcript_client.txt", audio_bytes, "text/plain")),
        ],
    )
    assert up_res.status_code == 200
    res_json = up_res.json()
    evidences = res_json["evidence_store"]["evidences"]
    src_types = {e["source_type"] for e in evidences}
    assert {"form", "contract", "image", "pdf", "audio"}.issubset(src_types)

    # Verify list endpoint & human review submission roundtrip
    list_res = client.get("/claims")
    assert list_res.status_code == 200
    listed = list_res.json()
    assert any(item["claim_id"] == "CLM-WEB-MIXED-TXT" for item in listed)

    rev_res = client.post(
        "/review/CLM-WEB-MIXED-TXT",
        json={
            "reviewer_decision": "approve_coverage",
            "reviewer_notes": "Verification visuelle confirmee par gestionnaire.",
        },
    )
    assert rev_res.status_code == 200
    assert rev_res.json()["status"] == "reviewed"

    queue_after = client.get("/claims").json()
    matched = next(item for item in queue_after if item["claim_id"] == "CLM-WEB-MIXED-TXT")
    assert matched["status"] == "reviewed"
    assert matched["reviewer_decision"] == "approve_coverage"
    get_settings.cache_clear()
