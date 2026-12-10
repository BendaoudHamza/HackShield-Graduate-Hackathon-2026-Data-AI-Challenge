"""Tests for VehiDE vision utilities, image quality gate, and FastAPI portal endpoints."""

from __future__ import annotations

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from vericlaim.api import app
from vericlaim.config import Settings
from vericlaim.vision.vehide import assess_image_quality, predict_raster_damage, resolve_vehide_paths


def test_image_quality_gate_and_prediction() -> None:
    settings = Settings.from_env()

    blank = Image.new("RGB", (240, 240), color=(255, 255, 255))
    q_blank = assess_image_quality(blank)
    assert not q_blank.ok

    textured = Image.new("RGB", (300, 220), color=(140, 150, 160))
    draw = ImageDraw.Draw(textured)
    draw.rectangle([40, 40, 250, 180], outline=(20, 20, 20), width=5)
    draw.line([50, 60, 230, 160], fill=(190, 30, 30), width=6)
    q_ok = assess_image_quality(textured)
    assert q_ok.ok

    pred = predict_raster_damage(textured, model_path=settings.vehide_model_path)
    assert pred.severity in {"minor", "moderate", "severe"}
    assert 0.0 <= pred.confidence <= 1.0


def test_vehide_paths_resolved_locally() -> None:
    settings = Settings.from_env()
    paths = resolve_vehide_paths(settings.vehide_dir)
    assert paths["train_annos"] is not None
    assert paths["val_annos"] is not None
    assert paths["train_img_dir"] is not None
    assert paths["val_img_dir"] is not None


def test_fastapi_portal_and_review_workflow() -> None:
    client = TestClient(app)

    r_health = client.get("/health")
    assert r_health.status_code == 200
    assert r_health.json()["team"] == "blackrock"

    r_portal = client.get("/")
    assert r_portal.status_code == 200
    assert "VeriClaim" in r_portal.text

    r_run = client.post("/cases/run-synthetic")
    assert r_run.status_code == 200
    items = r_run.json()
    assert len(items) == 5

    r_queue = client.get("/review-queue")
    assert r_queue.status_code == 200
    queued_ids = {q["claim_id"] for q in r_queue.json()}
    assert "CLM-SYN-002" in queued_ids
    assert "CLM-SYN-003" in queued_ids

    r_res = client.post(
        "/review/CLM-SYN-002/resolve",
        json={"reviewer": "adjuster-1", "final_decision": "covered", "notes": "Estimate received"},
    )
    assert r_res.status_code == 200
    assert r_res.json()["human_resolution"]["final_decision"] == "covered"
