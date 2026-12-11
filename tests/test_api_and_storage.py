"""Tests for FastAPI endpoints, SQLite storage, audit trail, and cross-claim dhash checks."""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.config import (
    get_ollama_base_url,
    get_ollama_embed_model,
    get_ollama_llm_model,
    get_ollama_num_predict,
    get_ollama_think,
)
from backend.main import app
from backend.storage import VeriClaimStorage, hamming_distance_hex


@pytest.fixture()
def isolated_client(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> TestClient:
    monkeypatch.setenv("VERICLAIM_DB_PATH", str(tmp_path / "vericlaim.db"))
    monkeypatch.setenv("VERICLAIM_UPLOADS_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("VERICLAIM_OFFLINE", "1")
    with TestClient(app) as client:
        yield client


def _make_crisp_png_bytes() -> bytes:
    img = np.full((256, 256, 3), 240, dtype=np.uint8)
    for x in range(16, 256, 32):
        cv2.line(img, (x, 0), (x, 255), (15, 15, 15), 2)
        cv2.line(img, (0, x), (255, x), (15, 15, 15), 2)
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


def test_hamming_distance_hex_helper() -> None:
    assert hamming_distance_hex("0000000000000000", "0000000000000000") == 0
    assert hamming_distance_hex("000000000000000f", "0000000000000000") == 4
    assert hamming_distance_hex("ffffffffffffffff", "0000000000000000") == 64


def test_health_endpoint(isolated_client: TestClient) -> None:
    resp = isolated_client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["offline_mode"] is True
    assert body["ollama_reachable"] is False
    assert body["yolo_model_ready"] is True
    assert body["llm_model"] == "qwen3.5:2b"
    assert body["embed_model"] == "embeddinggemma-2:270m"
    assert body["total_claims"] == 0


def test_seed_claims_detail_media_and_review_audit(isolated_client: TestClient) -> None:
    seed_resp = isolated_client.post("/api/claims/seed")
    assert seed_resp.status_code == 200
    seeded = {row["claim_id"]: row for row in seed_resp.json()}
    assert set(seeded.keys()) == {
        "CLM-SYN-001",
        "CLM-SYN-002",
        "CLM-SYN-003",
        "CLM-SYN-004",
    }
    assert seeded["CLM-SYN-001"]["decision"] == "covered"
    assert seeded["CLM-SYN-002"]["decision"] == "human_review"
    assert seeded["CLM-SYN-003"]["decision"] == "fraud_review"
    assert seeded["CLM-SYN-004"]["decision"] == "not_covered"

    list_resp = isolated_client.get("/api/claims")
    assert list_resp.status_code == 200
    assert len(list_resp.json()) == 4

    filtered_resp = isolated_client.get("/api/claims", params={"decision": "fraud_review"})
    assert filtered_resp.status_code == 200
    assert [c["claim_id"] for c in filtered_resp.json()] == ["CLM-SYN-003"]

    detail_resp = isolated_client.get("/api/claims/CLM-SYN-001")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["decision"]["eligible_amount_eur"] == 1550.0
    assert len(detail["audit_events"]) == 1
    assert {m["filename"] for m in detail["media"]} == {
        "damage-left-side.svg",
        "repair-estimate.txt",
    }

    media_resp = isolated_client.get("/api/claims/CLM-SYN-001/media/repair-estimate.txt")
    assert media_resp.status_code == 200
    assert "DEV-001" in media_resp.text

    bad_media_resp = isolated_client.get("/api/claims/CLM-SYN-001/media/..%5c.env")
    assert bad_media_resp.status_code in (400, 404)

    missing_resp = isolated_client.get("/api/claims/CLM-NONEXISTENT")
    assert missing_resp.status_code == 404

    rev_resp = isolated_client.post(
        "/api/claims/CLM-SYN-002/review",
        json={"action": "approve_covered", "reviewer_notes": "Repair quote verified manually."},
    )
    assert rev_resp.status_code == 200
    rev_body = rev_resp.json()
    assert rev_body["review_status"] == "approved"
    assert rev_body["reviewer_notes"] == "Repair quote verified manually."
    assert [ev["action"] for ev in rev_body["audit_events"]] == [
        "claim_evaluated",
        "approve_covered",
    ]


def test_multipart_evaluate_and_cross_claim_duplicate_dhash(
    isolated_client: TestClient,
) -> None:
    png_bytes = _make_crisp_png_bytes()
    txt_bytes = (
        b"DEVIS DE REPARATION\n"
        b"Reference: DEV-777\n"
        b"Zone: aile avant gauche\n"
        b"Montant total TTC: 1850 EUR\n"
        b"Date du devis: 2026-11-18\n"
    )

    claim_one = {
        "claim_id": "CLM-DUP-001",
        "policy_id": "POL-SYN-AUTO-001",
        "incident": {
            "date": "2026-11-17",
            "type": "collision",
            "damage_zone": "aile avant gauche",
            "description": "Lateral impact while parking.",
        },
        "estimated_amount_eur": 1850,
    }

    resp_1 = isolated_client.post(
        "/api/claims/evaluate",
        data={"claim_json": json.dumps(claim_one)},
        files=[
            ("images", ("damage_photo.png", png_bytes, "image/png")),
            ("documents", ("repair_quote.txt", txt_bytes, "text/plain")),
        ],
    )
    assert resp_1.status_code == 200
    body_1 = resp_1.json()
    assert body_1["claim_id"] == "CLM-DUP-001"
    img_evs_1 = [
        ev for ev in body_1["evidence_store"]["evidences"] if ev["source_type"] == "image"
    ]
    assert len(img_evs_1) == 1
    assert "dhash" in img_evs_1[0]["attributes"]

    uploaded_media = isolated_client.get(
        "/api/claims/CLM-DUP-001/media/repair_quote.txt"
    )
    assert uploaded_media.status_code == 200
    assert "DEV-777" in uploaded_media.text

    # Re-use the exact same image bytes on a second distinct claim -> duplicate_image_across_claims
    claim_two = {
        **claim_one,
        "claim_id": "CLM-DUP-002",
        "policy_id": "POL-SYN-AUTO-002",
    }
    resp_2 = isolated_client.post(
        "/api/claims/evaluate",
        data={"claim_json": json.dumps(claim_two)},
        files=[
            ("images", ("damage_photo.png", png_bytes, "image/png")),
            ("documents", ("repair_quote.txt", txt_bytes, "text/plain")),
        ],
    )
    assert resp_2.status_code == 200
    body_2 = resp_2.json()
    assert body_2["decision"]["decision"] == "fraud_review"
    assert body_2["decision"]["fraud_score"] >= 0.6
    assert any(
        "duplicate_image_across_claims" in sig
        for sig in body_2["decision"]["fraud_signals"]
    )
    assert any("CLM-DUP-001" in sig for sig in body_2["decision"]["fraud_signals"])


def test_metrics_endpoint_returns_eval_vision_rag_and_queue_counts(
    isolated_client: TestClient,
) -> None:
    isolated_client.post("/api/claims/seed")
    resp = isolated_client.get("/api/metrics")
    assert resp.status_code == 200
    data = resp.json()

    assert data["eval_report"] is not None
    assert data["eval_report"]["official_regression"]["all_passed"] is True
    assert data["vision_metrics"] is not None
    assert data["vision_metrics"]["model"] == "yolov8n"
    assert data["rag_benchmark"] is not None
    assert "lexical_bm25" in data["rag_benchmark"]["retrievers"]
    assert data["queue_counts"]["by_decision"]["covered"] == 1
    assert data["queue_counts"]["by_decision"]["fraud_review"] == 1
    assert data["queue_counts"]["by_decision"]["not_covered"] == 1
    assert data["queue_counts"]["by_decision"]["human_review"] == 1


def test_frontend_static_assets_served_at_root(isolated_client: TestClient) -> None:
    for path, expected_snippet in (
        ("/", "VeriClaim"),
        ("/styles.css", "--navy: #00008F"),
        ("/app.js", "renderThresholdSweepChart"),
        ("/charts.js", "renderVisionApChart"),
    ):
        resp = isolated_client.get(path)
        assert resp.status_code == 200
        assert expected_snippet in resp.text


def test_centralized_config_and_per_request_offline_toggle(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("OLLAMA_LLM_MODEL", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    assert get_ollama_llm_model() == "qwen3.5:2b"
    assert get_ollama_embed_model() == "embeddinggemma-2:270m"
    assert get_ollama_think() is False
    assert get_ollama_num_predict() == 220

    monkeypatch.setenv("OLLAMA_MODEL", "custom-legacy:1b")
    assert get_ollama_llm_model() == "custom-legacy:1b"
    monkeypatch.setenv("OLLAMA_LLM_MODEL", "qwen3.5:2b")
    assert get_ollama_llm_model() == "qwen3.5:2b"
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434/")
    assert get_ollama_base_url() == "http://127.0.0.1:11434"

    # Explicit ?offline=true works fast even when VERICLAIM_OFFLINE is unset.
    monkeypatch.setenv("VERICLAIM_DB_PATH", str(tmp_path / "toggle.db"))
    monkeypatch.setenv("VERICLAIM_OFFLINE", "0")
    with TestClient(app) as client:
        seed_resp = client.post("/api/claims/seed", params={"offline": "true"})
        assert seed_resp.status_code == 200
        assert len(seed_resp.json()) == 4
        detail = client.get("/api/claims/CLM-SYN-001").json()
        assert detail["mode"] == "offline"
        assert detail["decision"]["letter_source"] == "template_fallback"


def _upload_claim(claim_id: str) -> dict[str, object]:
    return {
        "claim_id": claim_id,
        "policy_id": "POL-SYN-AUTO-001",
        "incident": {
            "date": "2026-11-17",
            "type": "collision",
            "description": "Lateral impact while parking.",
        },
        "estimated_amount_eur": 1850,
    }


def test_upload_rejects_unsupported_extension(isolated_client: TestClient) -> None:
    resp = isolated_client.post(
        "/api/claims/evaluate",
        data={"claim_json": json.dumps(_upload_claim("CLM-UP-BAD-EXT"))},
        files=[("images", ("payload.txt", b"not-an-image", "text/plain"))],
    )
    assert resp.status_code == 400
    assert "Unsupported images file type" in resp.json()["detail"]


def test_upload_rejects_oversized_file(
    isolated_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VERICLAIM_MAX_UPLOAD_BYTES", "1024")
    resp = isolated_client.post(
        "/api/claims/evaluate",
        data={"claim_json": json.dumps(_upload_claim("CLM-UP-BIG"))},
        files=[("images", ("damage.png", _make_crisp_png_bytes(), "image/png"))],
    )
    assert resp.status_code == 413


def test_upload_sanitizes_reserved_and_traversal_names(
    isolated_client: TestClient,
) -> None:
    resp = isolated_client.post(
        "/api/claims/evaluate",
        data={"claim_json": json.dumps(_upload_claim("CLM-UP-NAME"))},
        files=[
            ("images", ("CON.png", _make_crisp_png_bytes(), "image/png")),
            (
                "documents",
                (
                    "../../repair quote.txt",
                    b"Reference: DEV-900\nMontant total TTC: 1850 EUR\nDate du devis: 2026-11-18\n",
                    "text/plain",
                ),
            ),
        ],
    )
    assert resp.status_code == 200
    names = {media["filename"] for media in resp.json()["media"]}
    assert "file_1_CON.png" in names
    assert "repair_quote.txt" in names


def test_storage_closes_connections_and_enables_wal(tmp_path: Path) -> None:
    import sqlite3

    storage = VeriClaimStorage(tmp_path / "wal_check.db")
    storage.init_db()
    with storage._connect() as conn:
        mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
        timeout = conn.execute("PRAGMA busy_timeout;").fetchone()[0]
    assert str(mode).lower() == "wal"
    assert int(timeout) == 3000
    with pytest.raises(sqlite3.ProgrammingError):
        conn.execute("SELECT 1;")
