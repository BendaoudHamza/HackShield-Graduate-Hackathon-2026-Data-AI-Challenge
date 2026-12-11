"""Tests for the HTTP API surface."""

import pytest
from fastapi.testclient import TestClient

from vericlaim.api import create_app
from vericlaim.config import Settings
from vericlaim.ingest.policy import PolicyBook
from vericlaim.pipeline import Pipeline
from vericlaim.reasoning.clauses import load_clause_registry


@pytest.fixture()
def client(tmp_path, synthetic_dir):
    registry = load_clause_registry(
        synthetic_dir / "contracts" / "auto-policy-synthetic.md"
    )
    book = PolicyBook.from_json(synthetic_dir / "policies.json")
    pipeline = Pipeline(registry, book, Settings(var_dir=tmp_path / "var"))
    return TestClient(create_app(pipeline))


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_process_sample_claim(client, sample_claim_dir):
    response = client.post("/claims", json={"path": str(sample_claim_dir)})

    assert response.status_code == 200
    payload = response.json()
    assert payload["run_id"]
    assert payload["decision"]["claim_id"] == "CLM-DEMO-001"
    assert payload["decision"]["decision"] == "covered"
    assert payload["decision"]["eligible_amount_eur"] == 1550.0

    stored = client.get(f"/claims/{payload['run_id']}")
    assert stored.status_code == 200
    assert stored.json()["claim_id"] == "CLM-DEMO-001"


def test_unknown_run_returns_404(client):
    assert client.get("/claims/unknown").status_code == 404


def test_missing_folder_returns_404(client, tmp_path):
    response = client.post(
        "/claims", json={"path": str(tmp_path / "does-not-exist")}
    )
    assert response.status_code == 404


def _flat_files(sample_claim_dir):
    return [
        ("files", (path.name, path.read_bytes()))
        for path in sorted(sample_claim_dir.iterdir())
        if path.is_file()
    ]


def test_upload_flat_claim(client, sample_claim_dir):
    response = client.post("/claims/upload", files=_flat_files(sample_claim_dir))

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["decision"]["claim_id"] == "CLM-DEMO-001"
    assert payload["decision"]["decision"] == "covered"
    assert payload["decision"]["eligible_amount_eur"] == 1550.0
    stored = client.get(f"/claims/{payload['run_id']}")
    assert stored.status_code == 200


def test_upload_zip_single_claim(client, sample_claim_dir):
    import io
    import zipfile

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for path in sample_claim_dir.iterdir():
            if path.is_file():
                archive.write(path, f"demo/{path.name}")
    response = client.post(
        "/claims/upload",
        files=[("files", ("claim.zip", buffer.getvalue(), "application/zip"))],
    )

    assert response.status_code == 200, response.text
    assert response.json()["decision"]["claim_id"] == "CLM-DEMO-001"


def test_upload_zip_batch(client, sample_claim_dir, tmp_path):
    import io
    import json
    import shutil
    import zipfile

    second = tmp_path / "second"
    shutil.copytree(sample_claim_dir, second)
    payload = json.loads((second / "claim.json").read_text(encoding="utf-8"))
    payload["claim_id"] = "CLM-DEMO-002"
    (second / "claim.json").write_text(json.dumps(payload), encoding="utf-8")

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for folder, name in ((sample_claim_dir, "a"), (second, "b")):
            for path in folder.iterdir():
                if path.is_file():
                    archive.write(path, f"{name}/{path.name}")
    response = client.post(
        "/claims/upload",
        files=[("files", ("batch.zip", buffer.getvalue(), "application/zip"))],
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["count"] == 2
    assert {item["decision"]["claim_id"] for item in body["claims"]} == {
        "CLM-DEMO-001",
        "CLM-DEMO-002",
    }


def test_upload_rejects_zip_slip(client):
    import io
    import zipfile

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("../evil.txt", "owned")
    response = client.post(
        "/claims/upload",
        files=[("files", ("evil.zip", buffer.getvalue(), "application/zip"))],
    )

    assert response.status_code == 400
    assert "unsafe path" in response.json()["detail"]


def test_upload_requires_claim_json(client):
    response = client.post(
        "/claims/upload",
        files=[("files", ("readme.txt", b"hello"))],
    )

    assert response.status_code == 400
    assert "claim.json" in response.json()["detail"]


def test_upload_rejects_zip_mixed_with_files(client):
    response = client.post(
        "/claims/upload",
        files=[
            ("files", ("claim.zip", b"PK\x03\x04", "application/zip")),
            ("files", ("readme.txt", b"hello")),
        ],
    )

    assert response.status_code == 400
    assert "ZIP alone" in response.json()["detail"]
