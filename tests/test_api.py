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
