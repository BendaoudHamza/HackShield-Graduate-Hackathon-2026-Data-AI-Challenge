"""HTTP tests for POST /claims: the kit cases go through the real pipeline, plus the degraded inputs."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402

import vericlaim.api as api  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SYN = ROOT / "data" / "synthetic-dataset"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.chdir(ROOT)  # the contract and policy paths are relative to the repository
    load = api._detector  # kept: a test may monkeypatch api._detector
    load.cache_clear()  # VERICLAIM_DETECTOR is read when the detector is first loaded
    yield TestClient(api.app)
    load.cache_clear()


def _kit_claims() -> dict[str, dict]:
    return {c["claim_id"]: c for c in json.loads((SYN / "claims.json").read_text(encoding="utf-8"))}


def _submit(client, claim_id, form_bytes, attachments):
    files = [("claim_form", ("claims.json", io.BytesIO(form_bytes), "application/json"))]
    for rel in attachments:
        ctype = "image/svg+xml" if rel.endswith(".svg") else "text/plain"
        target = "images" if rel.endswith(".svg") else "documents"
        files.append((target, (Path(rel).name, (SYN / rel).read_bytes(), ctype)))
    return client.post("/claims", data={"claim_id": claim_id}, files=files)


def _submit_kit(client, claim_id, attachments=None):
    claim = _kit_claims()[claim_id]
    form = json.dumps(list(_kit_claims().values())).encode()
    return _submit(client, claim_id, form, claim["attachments"] if attachments is None else attachments)


def test_kit_case_001_is_covered_automatically(client):
    r = _submit_kit(client, "CLM-SYN-001")
    assert r.status_code == 201
    body = r.json()
    assert body["decision"]["decision"] == "covered"
    assert body["decision"]["route"] == "automatic"
    assert body["decision"]["eligible_amount_eur"] == 1550
    assert {"C-01", "C-05"} <= set(body["decision"]["citations"])
    assert [s["stage"] for s in body["stages"]][:2] == ["intake", "form_agent"]
    assert body["stages"][-1]["stage"] == "citation_validator"


def test_kit_case_002_goes_to_human_review_when_evidence_is_missing(client):
    # the kit's CLM-SYN-002 has only the front-bumper photo: the key damage evidence is missing
    r = _submit_kit(client, "CLM-SYN-002")
    assert r.status_code == 201
    assert r.json()["decision"]["route"] == "human_review"
    assert "C-03" in r.json()["decision"]["citations"]


def test_kit_case_003_goes_to_fraud_review_without_accusation(client):
    r = _submit_kit(client, "CLM-SYN-003")
    body = r.json()
    assert body["decision"]["route"] == "fraud_review"
    assert "C-04" in body["decision"]["citations"]
    assert body["decision"]["decision"] == "undetermined"


def test_kit_case_004_is_not_covered(client):
    body = _submit_kit(client, "CLM-SYN-004").json()
    assert body["decision"]["decision"] == "not_covered"
    assert "C-02" in body["decision"]["citations"]


def test_every_citation_points_to_an_evidence_item(client):
    body = _submit_kit(client, "CLM-SYN-001").json()
    evidence_ids = {e["evidence_id"] for e in body["evidence"]}
    for cite in body["decision"]["citations"]:
        if cite.startswith("ev-"):
            assert cite in evidence_ids


def test_invalid_json_form_is_routed_to_human_review_without_crashing(client):
    r = _submit(client, "CLM-SYN-001", b"{not json", [])
    assert r.status_code == 201
    assert r.json()["decision"]["route"] == "human_review"
    assert "invalid_input" in r.json()["decision"]["error_states"]


def test_claim_id_missing_from_the_form_is_rejected(client):
    r = _submit(client, "CLM-NOPE", json.dumps(list(_kit_claims().values())).encode(), [])
    assert r.status_code == 422


def test_invalid_claim_id_is_rejected(client):
    r = _submit(client, "../escape", b"{}", [])
    assert r.status_code == 422


def test_health_reports_detector_and_ocr(client):
    body = client.get("/health").json()
    assert body["status"] == "ok"
    assert isinstance(body["detector_loaded"], bool) and isinstance(body["ocr"], bool)
    assert body["detector"] == "loaded" if body["detector_loaded"] else body["detector"]


def test_detector_can_be_switched_off(client, monkeypatch):
    monkeypatch.setenv("VERICLAIM_DETECTOR", "off")
    body = client.get("/health").json()
    assert body["detector_loaded"] is False
    assert body["detector"] == "vision disabled by configuration"


def test_uploaded_raster_photo_goes_through_the_detector(client, monkeypatch, tmp_path):
    pytest.importorskip("PIL")
    from tests.test_vision import FakeDetector, _det, _photo

    monkeypatch.setattr(api, "_detector", lambda: (FakeDetector([_det("dent", 0.9)]), "loaded"))
    claim = _kit_claims()["CLM-SYN-001"]
    files = [("claim_form", ("claims.json", io.BytesIO(json.dumps([claim]).encode()), "application/json")),
             ("images", ("photo.jpg", _photo(tmp_path / "photo.jpg").read_bytes(), "image/jpeg"))]
    body = client.post("/claims", data={"claim_id": "CLM-SYN-001"}, files=files).json()
    vision = [e for e in body["evidence"] if e["method"] == "vision_model"]
    assert vision, [e["method"] for e in body["evidence"]]
    assert any(s["stage"] == "image_agent" and s["status"] == "ok" for s in body["stages"])
