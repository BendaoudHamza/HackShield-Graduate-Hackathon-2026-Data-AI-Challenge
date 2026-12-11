import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.routes import claims
from app.core.config import Settings, get_settings
from app.main import app
from app.schemas.claim_processing import ClaimProcessingResponse

ROOT = Path(__file__).resolve().parents[2]
URL = "/api/v1/claims/analyze"


@pytest.fixture
def client(tmp_path):
    settings = Settings(
        _env_file=None, upload_dir=tmp_path, data_dir=ROOT / "data", contracts_dir=ROOT / "contracts",
        gemini_api_key=None, gemini_model=None, groq_api_key="",
    )
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.pop(get_settings, None)


def _claim(attachments=None):
    return {
        "claim_id": "CLM-API-TEST",
        "policy_id": "POL-SYN-AUTO-001",
        "incident": {"date": "2026-11-17", "description": "Impact while parking."},
        "estimated_amount_eur": 1850,
        "attachments": [] if attachments is None else attachments,
    }


def _parts(raw_claim, *uploads, letter=None):
    parts = [("claim", (None, json.dumps(raw_claim)))]
    if letter is not None:
        parts.append(("generate_letter", (None, letter)))
    parts.extend(("attachments", part) for part in uploads)
    return parts


def test_multipart_claim_returns_structured_analysis(client):
    response = client.post(URL, files=_parts(_claim(), letter="true"))

    assert response.status_code == 200, response.text
    result = ClaimProcessingResponse.model_validate_json(response.content)
    assert result.claim_id == "CLM-API-TEST"
    assert result.evidence_store is not None
    assert result.decision is not None and result.decision.route == "human_review"
    assert result.letter is not None
    assert result.evidence
    assert result.processing_ms >= 0


def test_only_request_uploads_are_available_and_temporary(client, tmp_path, monkeypatch):
    outside_submission = tmp_path / "missing.txt"
    outside_submission.write_text("A file outside the submission directory.")
    seen = []
    analyze = claims.analyze_claim

    async def inspect_staging(raw_claim, *, base_dir, allowed_root, **kwargs):
        assert base_dir == allowed_root and base_dir.parent == tmp_path
        assert (base_dir / "estimate.txt").read_bytes() == b"Repair estimate."
        assert not (base_dir / "missing.txt").exists()
        seen.append(base_dir)
        return await analyze(raw_claim, base_dir=base_dir, allowed_root=allowed_root, **kwargs)

    monkeypatch.setattr(claims, "analyze_claim", inspect_staging)
    body = _parts(_claim(["estimate.txt", "missing.txt"]), ("estimate.txt", b"Repair estimate.", "text/plain"))
    response = client.post(URL, files=body)

    assert response.status_code == 200, response.text
    result = ClaimProcessingResponse.model_validate_json(response.content)
    assert result.status == "partial"
    assert any(error.code == "attachment_not_found" for error in result.errors)
    assert len(seen) == 1 and not seen[0].exists()
    assert outside_submission.exists()


@pytest.mark.parametrize("name", ["../outside.txt", "nested/inside.txt", r"C:\secret.txt", "NUL.txt"])
def test_unsafe_declared_paths_are_rejected(client, name):
    response = client.post(URL, files=_parts(_claim([name])))

    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "invalid_attachment_name"


def test_undeclared_and_duplicate_uploads_are_rejected(client):
    uploaded = ("estimate.txt", b"Repair estimate.", "text/plain")
    undeclared = client.post(URL, files=_parts(_claim([]), uploaded))
    duplicate = client.post(URL, files=_parts(_claim(["estimate.txt"]), uploaded, uploaded))

    assert undeclared.json()["detail"]["code"] == "undeclared_attachment_upload"
    assert duplicate.json()["detail"]["code"] == "duplicate_attachment_upload"


def test_invalid_json_multipart_and_claim_contract_are_handled(client):
    invalid_json = client.post(URL, files={"claim": (None, '{"claim_id":')})
    duplicate_json_keys = client.post(URL, files={"claim": (None, '{"claim_id":"1","claim_id":"2"}')})
    invalid_claim = client.post(URL, files=_parts({"claim_id": "CLM-INVALID"}))
    invalid_multipart = client.post(URL, headers={"Content-Type": "multipart/form-data"}, content=b"")
    truncated_multipart = client.post(
        URL, headers={"Content-Type": "multipart/form-data; boundary=claim"},
        content=b'--claim\r\nContent-Disposition: form-data; name="claim"\r\n\r\n{}\r\n',
    )
    wrong_content_type = client.post(URL, json=_claim())

    assert invalid_json.status_code == duplicate_json_keys.status_code == 422
    assert invalid_json.json()["detail"]["code"] == "invalid_claim_json"
    assert invalid_claim.status_code == 422
    assert invalid_claim.json()["errors"][0]["code"] == "claim_validation_failed"
    assert invalid_multipart.status_code == truncated_multipart.status_code == 400
    assert wrong_content_type.status_code == 415


def test_body_and_file_size_are_bounded(client, monkeypatch):
    monkeypatch.setattr(claims, "MAX_ATTACHMENT_BYTES", 4)
    upload = client.post(URL, files=_parts(_claim(["a.txt"]), ("a.txt", b"12345", "text/plain")))
    assert upload.status_code == 413
    assert upload.json()["detail"]["code"] == "attachment_too_large"

    monkeypatch.setattr(claims, "MAX_CLAIM_BYTES", 2)
    claim = client.post(URL, files=_parts(_claim([])))
    assert claim.status_code == 413
    assert claim.json()["detail"]["code"] == "claim_json_too_large"

    monkeypatch.setattr(claims, "MAX_REQUEST_BYTES", 5)
    headers = {"Content-Type": "multipart/form-data; boundary=abc"}
    declared_length = client.post(URL, headers=headers, content=b"--abc-")
    streamed = client.post(URL, headers=headers, content=iter([b"--abc", b"-"]))
    assert declared_length.status_code == streamed.status_code == 413
    assert streamed.json()["detail"]["code"] == "request_too_large"


def test_openapi_exposes_multipart_and_response_schema(client):
    operation = client.get("/openapi.json").json()["paths"][URL]["post"]
    request = operation["requestBody"]["content"]["multipart/form-data"]["schema"]
    response = operation["responses"]["200"]["content"]["application/json"]["schema"]

    assert request["required"] == ["claim"]
    assert request["properties"]["attachments"]["items"]["format"] == "binary"
    assert response["$ref"].endswith("/ClaimProcessingResponse")
