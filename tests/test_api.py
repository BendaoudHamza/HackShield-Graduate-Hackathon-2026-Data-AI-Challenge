"""Integration tests for the offline review portal and its saved run artifacts."""

import base64
import hashlib
import json
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from vericlaim import __version__
from vericlaim.api.app import create_app
from vericlaim.config import DATA_DIR, REPO_ROOT, Settings
from vericlaim.pipeline.output import DECISION_FILE, REJECTED_DECISION_FILE, RESULT_FILE

CLAIM_ID = "CLM-SYN-001"
CLAIM = f"/claims/{CLAIM_ID}"
METRICS_FILE = REPO_ROOT / "results" / "metrics.json"


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(runs_dir=tmp_path)) as portal:
        yield portal


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def data_fingerprint():
    return {
        str(path.relative_to(DATA_DIR)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(DATA_DIR.rglob("*")) if path.is_file()
    }


def test_portal_and_health_do_not_run_claims(client, tmp_path):
    response = client.get("/")
    assert response.status_code == 200
    assert response.headers["content-type"] == "text/html; charset=utf-8"
    assert "VeriClaim" in response.text
    assert "Claims Review" in response.text
    assert "Evaluation &amp; Metrics" in response.text
    assert "https://" not in response.text
    assert "innerHTML" not in response.text
    assert "http://" not in response.text
    policy = response.headers["content-security-policy"]
    assert "default-src 'self'" in policy and "connect-src 'self'" in policy
    assert client.get("/health").json() == {
        "status": "ok",
        "version": __version__,
        "offline": True,
        "claims_loaded": 4,
        "metrics_available": True,
        "vision_model": None,
    }
    assert not list(tmp_path.iterdir())


def test_list_claims_runs_missing_claims_and_reuses_saved_outputs(client, tmp_path):
    response = client.get("/claims")
    assert response.status_code == 200
    claims = response.json()["claims"]
    assert [
        (claim["claim_id"], claim["decision"], claim["route"], claim["fraud_risk"]) for claim in claims
    ] == [
        ("CLM-SYN-001", "covered", "automatic", "low"),
        ("CLM-SYN-002", "undetermined", "human_review", "unknown"),
        ("CLM-SYN-003", "undetermined", "fraud_review", "high"),
        ("CLM-SYN-004", "not_covered", "automatic", "low"),
    ]
    assert claims[0] == {
        "claim_id": CLAIM_ID,
        "policy_id": "POL-SYN-AUTO-001",
        "incident_date": "2026-11-17",
        "incident_type": "collision",
        "declared_amount_eur": 1850,
        "processing_status": "completed",
        "decision_status": "decided",
        "decision": "covered",
        "outcome": "covered",
        "route": "automatic",
        "fraud_risk": "low",
        "fraud_score": 0,
        "eligible_amount_eur": 1550,
        "needs_human_review": False,
        "error_states": [],
        "has_review": False,
        "review_action": None,
        "perturbation_mode": None,
    }
    results = [tmp_path / claim["claim_id"] / RESULT_FILE for claim in claims]
    timestamps = [path.stat().st_mtime_ns for path in results]
    assert client.get("/claims").json() == response.json()
    assert [path.stat().st_mtime_ns for path in results] == timestamps


def test_claim_detail_and_attachments(client):
    response = client.get(CLAIM)
    assert response.status_code == 200
    detail = response.json()
    assert detail["claim"]["claim_id"] == detail["evidence_store"]["claim_id"] == CLAIM_ID
    assert detail["result"]["decision_status"] == "decided"
    assert detail["decision"]["eligible_amount_eur"] == 1550
    assert detail["rejected_decision"] is detail["review"] is detail["perturbation_mode"] is None
    assert detail["clauses"]["C-05"]["text"]
    image, estimate = detail["attachments"]
    assert image == {
        "index": 0, "path": "../sample-claim/damage-left-side.svg", "filename": "damage-left-side.svg",
        "kind": "image", "status": "ok", "url": CLAIM + "/attachments/0",
    }
    response = client.get(image["url"])
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/svg+xml"
    assert response.content == (DATA_DIR / "sample-claim" / image["filename"]).read_bytes()
    response = client.get(estimate["url"])
    assert response.status_code == 200
    assert response.headers["content-type"] == "text/plain; charset=utf-8"
    assert "1850 EUR" in response.text
    assert client.get(CLAIM + "/attachments/99").status_code == 404
    assert client.get(CLAIM + "/attachments/-1").status_code == 404


@pytest.mark.parametrize("claim_id", ["UNKNOWN", "CLM..SYN", "%2e%2e", "bad%5cid", "x%2Fy"])
def test_rejects_unknown_or_unsafe_claim_ids_on_all_routes(client, tmp_path, claim_id):
    path = "/claims/" + claim_id
    assert client.get(path).status_code in {404, 422}
    assert client.get(path + "/attachments/0").status_code in {404, 422}
    assert client.post(path + "/review", json={"action": "confirm", "reason": "Evidence checked."}).status_code in {404, 422}
    assert client.post(path + "/perturb", json={"mode": "reset"}).status_code in {404, 422}
    assert not list(tmp_path.iterdir())


def test_does_not_follow_foreign_run_or_attachment_symlinks(client, tmp_path):
    run = tmp_path / CLAIM_ID
    other = tmp_path / "other"
    other.mkdir()
    run.symlink_to(other, target_is_directory=True)
    assert client.get(CLAIM).status_code == 404
    run.unlink()
    response = client.post(CLAIM + "/perturb", json={"mode": "backdated_pdf"})
    assert response.status_code == 200
    sandbox = run / "_perturbed"
    sandbox.rename(other / "sandbox")
    sandbox.symlink_to(other / "sandbox", target_is_directory=True)
    assert client.get(CLAIM + "/attachments/0").status_code == 404


def test_human_review_actions_update_disk_and_claim_views(client, tmp_path):
    path = tmp_path / CLAIM_ID / "review.json"
    for action, override in [("confirm", None), ("override", "not_covered"), ("request_document", None)]:
        body = {"action": action, "reason": "  Checked the estimate.  "}
        if override:
            body.update(override_decision=override, reviewer="reviewer-1")
        response = client.post(CLAIM + "/review", json=body)
        assert response.status_code == 200
        saved = response.json()
        assert saved == read_json(path)
        assert saved["claim_id"] == CLAIM_ID
        assert saved["action"] == action
        assert saved["reason"] == "Checked the estimate."
        assert saved["override_decision"] == override
        assert saved["reviewer"] == body.get("reviewer", "adjuster")
        assert datetime.fromisoformat(saved["reviewed_at"]).utcoffset() == timedelta(0)
        assert saved["decision_snapshot"]["decision_status"] == "decided"
        assert saved["decision_snapshot"]["decision"]["decision"] == "covered"
        assert client.get(CLAIM).json()["review"] == saved

    summary = client.get("/claims").json()["claims"][0]
    assert summary["has_review"] is True
    assert summary["review_action"] == "request_document"
    assert not list(path.parent.glob("*.tmp"))


@pytest.mark.parametrize("body", [
    {"action": "confirm", "reason": ""},
    {"action": "confirm", "reason": "   "},
    {"action": "confirm", "reason": " ab "},
    {"action": "confirm", "reason": 123},
    {"action": "override", "reason": "Checked."},
    {"action": "override", "reason": "Checked.", "override_decision": "maybe"},
    {"action": "confirm", "reason": "Checked.", "override_decision": "covered"},
    {"action": "confirm", "reason": "Checked.", "unexpected": True},
    {"action": "confirm", "reason": "Checked.", "reviewer": ""},
    {"action": "confirm", "reason": "Checked.", "reviewer": "   "},
    {"action": "confirm", "reason": "Checked.", "reviewer": "r" * 81},
    {"action": "confirm", "reason": "x" * 2001},
])
def test_invalid_review_is_rejected_before_writing(client, tmp_path, body):
    assert client.post(CLAIM + "/review", json=body).status_code == 422
    assert not list(tmp_path.iterdir())


def test_invalid_perturbation_is_rejected_before_writing(client, tmp_path):
    for body in ({"mode": "unknown"}, {"mode": "reset", "path": "repair-estimate.pdf"}):
        assert client.post(CLAIM + "/perturb", json=body).status_code == 422
    assert not list(tmp_path.iterdir())


def test_each_live_perturbation_and_reset(client, tmp_path):
    run = tmp_path / CLAIM_ID

    def perturb(mode):
        response = client.post(CLAIM + "/perturb", json={"mode": mode})
        assert response.status_code == 200
        detail = response.json()
        assert client.get(CLAIM).json() == detail
        if mode != "reset":
            assert detail["perturbation_mode"] == mode
            assert detail["perturbation"] == read_json(run / "perturbation.json")
            assert detail["perturbation"]["description"]
        return detail

    data_before = data_fingerprint()
    original = client.get(CLAIM).json()
    backdated = perturb("backdated_pdf")
    decision = backdated["decision"]
    assert (decision["decision"], decision["route"]) == ("undetermined", "fraud_review")
    chronology = next(statement for statement in decision["reasoning"] if statement["kind"] == "chronology")
    assert {"C-04", "ev-form-incident-date", "ev-pdf-estimate-date"} <= set(chronology["cites"])
    response = client.get(backdated["attachments"][1]["url"])
    assert response.headers["content-type"] == "application/pdf"
    assert response.content == (DATA_DIR / "team-fixtures" / "repair-estimate-backdated.pdf").read_bytes()
    review = client.post(CLAIM + "/review", json={"action": "request_document", "reason": "Verify date."}).json()

    swapped = perturb("image_swap")
    decision = swapped["decision"]
    assert (decision["decision"], decision["route"]) == ("undetermined", "human_review")
    assert {"ev-image-front-clear", "ev-pdf-estimate-zones"} <= set(decision["citations"])
    assert swapped["review"] == review
    assert swapped["attachments"][1]["filename"] == "repair-estimate.txt"
    assert client.get(swapped["attachments"][0]["url"]).content == (
        DATA_DIR / "sample-claim" / "damage-front-bumper.svg"
    ).read_bytes()

    corrupt = perturb("corrupt_pdf")
    assert "extraction_failed" in corrupt["result"]["error_states"]
    assert corrupt["decision"]["route"] == "human_review"
    assert corrupt["decision"].get("eligible_amount_eur") is None
    assert {"ev-form-incident-date", "ev-policy-deductible"} <= {
        evidence["evidence_id"] for evidence in corrupt["evidence_store"]["evidences"]
    }
    assert client.get(corrupt["attachments"][1]["url"]).content == b"%PDF-1.7\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R"

    for mode, code in [("fake_citation", "unknown_evidence"), ("irrelevant_citation", "irrelevant")]:
        rejected = perturb(mode)
        assert rejected["decision"] is None
        assert rejected["result"]["decision_status"] == "citation_invalid"
        assert rejected["result"]["processing_status"] == "partial"
        citations = next(step for step in rejected["result"]["steps"] if step["name"] == "citation_validation")
        assert citations["status"] == "failed"
        assert rejected["rejected_decision"] == read_json(run / REJECTED_DECISION_FILE)
        assert not (run / DECISION_FILE).exists()
        assert not (run / "_perturbed").exists()
        assert read_json(run / RESULT_FILE)["decision_status"] == "citation_invalid"
        problem = next(problem for problem in rejected["rejected_decision"]["problems"] if problem["code"] == code)
        evidence_ids = {evidence["evidence_id"] for evidence in rejected["evidence_store"]["evidences"]}
        if code == "unknown_evidence":
            assert problem["citation"] == "ev-fake-999"
        else:
            assert problem["citation"] in evidence_ids
            assert problem["statement_index"] == 0

    reset = perturb("reset")
    assert reset["decision"] == original["decision"] == read_json(run / DECISION_FILE)
    assert reset["decision"]["eligible_amount_eur"] == 1550
    assert reset["review"] == review
    assert reset["rejected_decision"] is reset["perturbation_mode"] is None
    assert not (run / REJECTED_DECISION_FILE).exists()
    assert not (run / "perturbation.json").exists()
    assert not (run / "_perturbed").exists()
    assert reset["result"]["processing_status"] == "completed"
    assert data_fingerprint() == data_before


def test_estimate_swap_keeps_other_usable_documents(tmp_path):
    claim = read_json(DATA_DIR / "synthetic-dataset" / "claims.json")[0]
    notice = DATA_DIR / "heldout" / "attachments" / "hold-017-workshop-notice.txt"
    claim["attachments"] = [str(DATA_DIR / "synthetic-dataset" / path) for path in claim["attachments"]]
    claim["attachments"].append(str(notice))
    claims_path = tmp_path / "claims.json"
    claims_path.write_text(json.dumps(claim), encoding="utf-8")
    with TestClient(create_app(runs_dir=tmp_path / "runs", claims_path=claims_path)) as portal:
        response = portal.post(CLAIM + "/perturb", json={"mode": "backdated_pdf"})
        assert response.status_code == 200
        attachments = response.json()["attachments"]
        assert [item["filename"] for item in attachments] == [
            "damage-left-side.svg", notice.name, "repair-estimate.pdf",
        ]
        assert portal.get(attachments[1]["url"]).content == notice.read_bytes()


def test_metrics_and_charts(client):
    response = client.get("/metrics")
    assert response.status_code == 200
    metrics = response.json()
    assert metrics == read_json(METRICS_FILE)
    for path in metrics["charts"].values():
        response = client.get("/metrics/" + path)
        assert response.status_code == 200
        assert response.headers["content-type"] == "image/png"
        assert response.content.startswith(b"\x89PNG\r\n\x1a\n")
    for name in ("../metrics.json", "%2e%2e%2fmetrics.json", "confusion_matrix.svg", "CONFUSION_MATRIX.png"):
        assert client.get("/metrics/charts/" + name).status_code in {404, 422}


def test_missing_metrics_and_chart_outside_configured_directory(tmp_path):
    charts = tmp_path / "charts"
    charts.mkdir()
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"outside")
    (charts / "outside.png").symlink_to(outside)
    with TestClient(create_app(runs_dir=tmp_path / "runs", metrics_path=tmp_path / "missing.json", charts_dir=charts)) as portal:
        assert portal.get("/health").json()["metrics_available"] is False
        response = portal.get("/metrics")
        assert response.status_code == 404
        assert response.json()["detail"]
        assert portal.get("/metrics/charts/outside.png").status_code == 404
        assert portal.get("/metrics/charts/missing.png").status_code == 404


PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAAAAAA6fptVAAAACklEQVR4nGP4DwABAQEAsTj2FAAAAABJRU5ErkJggg==")


def upload(client, filename, content):
    return client.post(CLAIM + "/upload-photo", json={
        "filename": filename, "content_base64": base64.b64encode(content).decode(),
    })


def test_upload_photo_runs_offline_and_resets(client, tmp_path):
    data_before = data_fingerprint()
    original = client.get(CLAIM).json()
    response = upload(client, "../My Car Photo!.png", PNG)
    assert response.status_code == 200
    detail = response.json()
    assert client.get(CLAIM).json() == detail
    assert detail["perturbation_mode"] == "uploaded_photo"
    assert detail["perturbation"] == {
        "mode": "uploaded_photo", "description": "Replaced the damage photo with a photo uploaded in the portal.",
        "filename": "uploaded-My-Car-Photo.png",
    }
    photo, estimate = detail["attachments"]
    assert (photo["filename"], photo["kind"], photo["status"]) == ("uploaded-My-Car-Photo.png", "image", "ok")
    assert estimate["filename"] == "repair-estimate.txt"
    images = [item for item in detail["evidence_store"]["evidences"] if item["source_type"] == "image"]
    assert [(item["evidence_id"], item["confidence"], item["attributes"]["method"]) for item in images] == [
        ("ev-image-uploaded-my-car-photo-skipped", 0.0, "offline_no_vision_llm"),
    ]
    assert detail["decision"]["route"] == "human_review"
    response = client.get(photo["url"])
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content == PNG

    reset = client.post(CLAIM + "/perturb", json={"mode": "reset"}).json()
    assert reset["decision"] == original["decision"]
    assert reset["perturbation_mode"] is None
    assert not (tmp_path / CLAIM_ID / "_perturbed").exists()
    assert data_fingerprint() == data_before


@pytest.mark.parametrize("body, code", [
    ({"filename": "photo.gif", "content_base64": base64.b64encode(PNG).decode()}, 422),
    ({"filename": "photo", "content_base64": base64.b64encode(PNG).decode()}, 422),
    ({"filename": "photo.png"}, 422),
    ({"filename": "photo.png", "content_base64": base64.b64encode(PNG).decode(), "extra": 1}, 422),
    ({"filename": "photo.png", "content_base64": "not base64!!"}, 400),
    ({"filename": "photo.jpg", "content_base64": base64.b64encode(PNG).decode()}, 400),
    ({"filename": "photo.svg", "content_base64": base64.b64encode(b"<html></html>").decode()}, 400),
    ({"filename": "photo.png", "content_base64": base64.b64encode(PNG + b"\0" * (5 * 1024 * 1024)).decode()}, 400),
    ({"filename": "photo.png", "content_base64": "A" * 8_000_000}, 413),
])
def test_invalid_upload_is_rejected_before_writing(client, tmp_path, body, code):
    data_before = data_fingerprint()
    assert client.post(CLAIM + "/upload-photo", json=body).status_code == code
    assert not list(tmp_path.iterdir())
    assert data_fingerprint() == data_before


def test_upload_to_unknown_claim_is_rejected(client, tmp_path):
    response = client.post("/claims/UNKNOWN/upload-photo", json={
        "filename": "photo.png", "content_base64": base64.b64encode(PNG).decode()})
    assert response.status_code == 404
    assert not (tmp_path / "UNKNOWN").exists()


def test_letter_is_returned_for_valid_run_and_cleared_on_rejection(client, tmp_path):
    detail = client.get(CLAIM).json()
    assert detail["letter"] is not None
    assert f"# Projet de lettre de décision — dossier {CLAIM_ID}" in detail["letter"]
    assert "1 550,00 EUR" in detail["letter"]
    assert (tmp_path / CLAIM_ID / "letter.md").read_text(encoding="utf-8") == detail["letter"]

    rejected = client.post(CLAIM + "/perturb", json={"mode": "fake_citation"}).json()
    assert rejected["letter"] is None
    assert not (tmp_path / CLAIM_ID / "letter.md").exists()

    restored = client.post(CLAIM + "/perturb", json={"mode": "reset"}).json()
    assert restored["letter"] == detail["letter"]

    (tmp_path / CLAIM_ID / "letter.md").unlink()
    (tmp_path / CLAIM_ID / "letter.md").symlink_to(DATA_DIR / "sample-claim" / "repair-estimate.txt")
    assert client.get(CLAIM).status_code == 404


def test_vision_settings_survive_only_when_a_vision_model_is_configured(tmp_path):
    base = Settings(llm_api_key="sk-secret", llm_model="gpt", runs_dir=tmp_path, llm_base_url="http://localhost:11434/v1")
    with TestClient(create_app(runs_dir=tmp_path / "a", settings=base)) as portal:
        health = portal.get("/health").json()
        assert (health["offline"], health["vision_model"]) == (True, None)
    configured = Settings(llm_api_key="sk-secret", llm_model="gpt", runs_dir=tmp_path, vision_model="qwen2.5vl")
    with TestClient(create_app(runs_dir=tmp_path / "b", settings=configured)) as portal:
        health = portal.get("/health").json()
        assert (health["offline"], health["vision_model"]) == (False, "qwen2.5vl")
        assert "sk-secret" not in json.dumps(health)


def test_upload_rejects_oversized_body_and_malformed_media(client, tmp_path):
    # Header-only fake PNG (signature without valid image payload)
    assert upload(client, "fake.png", b"\x89PNG\r\n\x1a\nnot-a-real-png").status_code == 400
    # Malformed SVG (contains "<svg" substring but not valid XML)
    assert upload(client, "fake.svg", b"<svg broken").status_code == 400
    # Oversized raw HTTP body rejected before JSON parsing
    oversized = client.post(
        CLAIM + "/upload-photo",
        content=b'{"filename":"a.png","content_base64":"' + b"A" * (7 * 1024 * 1024) + b'"}',
        headers={"content-type": "application/json"},
    )
    assert oversized.status_code == 413
    # Valid upload creates private 0700 sandbox
    ok = upload(client, "valid.png", PNG)
    assert ok.status_code == 200
    sandbox = tmp_path / CLAIM_ID / "_perturbed"
    assert (sandbox.stat().st_mode & 0o777) == 0o700
