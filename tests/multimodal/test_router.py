from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.multimodal.devserver import app

from .conftest import SAMPLE

client = TestClient(app)


def post(agent: str, body: bytes, name: str):
    return client.post(f"/api/v1/multimodal/analyze/{agent}", content=body, headers={"x-filename": name})


def test_capabilities_reports_real_state():
    caps = client.get("/api/v1/multimodal/capabilities").json()
    assert caps["openai_vision"] is False  # no key in tests (conftest)
    assert "svg" in caps["accepted"]["vision"]


def test_vision_upload_returns_contract_result_and_sanitised_png():
    r = post("vision", (SAMPLE / "damage-left-side.svg").read_bytes(), "damage-left-side.svg")
    assert r.status_code == 200
    j = r.json()
    assert j["result"]["agent_name"] == "vision" and j["result"]["status"] == "success"
    assert j["preview_png_base64"].startswith("iVBOR")  # PNG, never the raw SVG back
    assert j["result"]["evidences"][0]["evidence_id"] == "ev-image-left-side-damage"


def test_document_upload_with_hostile_filename():
    r = post("document", (SAMPLE / "repair-estimate.txt").read_bytes(), "../../etc/passwd/repair estimate.txt")
    assert r.status_code == 200
    j = r.json()
    assert "/" not in j["filename"] and ".." not in j["filename"].split("_")[0]
    assert all(e["source_ref"].startswith(j["filename"] + "#") for e in j["result"]["evidences"])


@pytest.mark.parametrize(
    "agent,body,name,code",
    [
        ("vision", b"", "empty.png", 400),
        ("vision", b"MZ\x90\x00 executable", "x.exe", 415),
        ("vision", "Montant total: 10 EUR".encode(), "devis.txt", 415),
        ("document", b"\x00\x01binary\xff" * 20, "x.bin", 415),
        ("audio", b"abc", "x.wav", 415),  # route exists; content is not audio
    ],
)
def test_rejections(agent, body, name, code):
    assert post(agent, body, name).status_code == code


def test_missing_filename_header_rejected():
    assert client.post("/api/v1/multimodal/analyze/vision", content=b"abc").status_code == 422


def test_devserver_answers_503_for_absent_decision_api():
    """Claim routes are Douaa's API: the multimodal dev server says so instead of a bare 404."""
    from fastapi.testclient import TestClient

    from backend.multimodal.devserver import app

    client = TestClient(app)
    r = client.post("/api/v1/claims", json={})
    assert r.status_code == 503
    assert r.headers["x-vericlaim-service"] == "multimodal-dev"
    assert "API de décision non démarrée" in r.json()["detail"]
    # multimodal routes are not shadowed by the catch-all
    assert client.get("/api/v1/multimodal/health").status_code == 200
    assert client.get("/api/v1/multimodal/capabilities").status_code == 200


def test_measurements_expose_vehide_summary_only():
    body = client.get("/api/v1/multimodal/measurements").json()
    v = body["vehide"]
    assert v["split"] == "test" and v["images"] == 300
    assert v["summary"]["iou50"]["f1"] == 0.4103 and v["summary"]["image_damage_recall"] == 0.8867
    assert "rows" not in v  # per-image results (file names, boxes) are not exposed


def test_audio_upload_goes_to_the_audio_agent(monkeypatch):
    from pathlib import Path

    from backend.multimodal.audio import agent as audio_agent
    from backend.multimodal.audio.transcribe import Segment, Transcript

    def fake(path, filename, usage):
        usage.llm_calls += 1
        return Transcript(text="L'accident a eu lieu le 17 novembre 2026.", model="fake", language_code="fr", duration_s=4.0,
                          segments=[Segment(0.0, 4.0, "L'accident a eu lieu le 17 novembre 2026.", -0.1)], timestamps=True)

    monkeypatch.setattr(audio_agent, "transcribe", fake)
    wav = (Path(__file__).parent / "fixtures" / "declaration-vocale-synthetique.wav").read_bytes()
    r = post("audio", wav, "declaration.wav")
    assert r.status_code == 200
    body = r.json()
    assert body["detected_kind"] == "audio" and body["preview_png_base64"] is None
    ids = [e["evidence_id"] for e in body["result"]["evidences"]]
    assert ids == ["ev-audio-declaration-transcript", "ev-audio-declaration-incident-date"]


def test_audio_agent_refuses_non_audio_content():
    assert post("audio", b"%PDF-1.7 not audio", "fake.wav").status_code == 415
