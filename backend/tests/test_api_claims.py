"""Tests of the claim endpoints (in-process app, temporary database, offline pipeline)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from vericlaim.api.claims import _safe_name
from vericlaim.api.main import create_app
from vericlaim.config import REPO_ROOT, Settings
from vericlaim.orchestrator import Pipeline
from vericlaim.rag import ContractRetriever, build_retriever
from vericlaim.schemas import ClaimResult
from vericlaim.storage import ClaimRepository, StorageError, StoredRun

SAMPLE = REPO_ROOT / "data" / "sample-claim"


def _settings(tmp_path: Path) -> Settings:
    return Settings(  # type: ignore[call-arg]
        _env_file=None, llm_enabled=False, rag_use_dense=False, db_path=tmp_path / "api.db"
    )


@pytest.fixture(scope="module")
def retriever() -> ContractRetriever:
    return build_retriever(Settings(_env_file=None, rag_use_dense=False))  # type: ignore[call-arg]


@pytest.fixture
def client(tmp_path: Path, retriever: ContractRetriever) -> TestClient:
    settings = _settings(tmp_path)
    pipeline = Pipeline(settings, retriever=retriever, image_agent=None)
    return TestClient(create_app(settings, pipeline=pipeline))


def _assert_no_local_path(text: str) -> None:
    """Responses never reveal where the repository lives on disk."""
    assert REPO_ROOT.name not in text


# --- dataset cases -----------------------------------------------------------------------------


def test_list_cases(client: TestClient) -> None:
    body = client.get("/cases").json()
    ids = [c["claim_id"] for c in body]
    assert ids == ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004", "CLM-DEMO-001"]
    assert body[3]["incident_type"] == "mechanical_failure"
    assert body[4]["source"] == "sample"


@pytest.mark.parametrize(
    ("case", "decision", "route"),
    [
        ("CLM-SYN-001", "covered", "automatic"),
        ("CLM-SYN-002", "undetermined", "human_review"),
        ("CLM-SYN-003", "undetermined", "fraud_review"),
        ("CLM-SYN-004", "not_covered", "automatic"),
        ("CLM-DEMO-001", "covered", "automatic"),
    ],
)
def test_run_case(client: TestClient, case: str, decision: str, route: str) -> None:
    response = client.post(f"/cases/{case}/run")
    assert response.status_code == 200
    body = response.json()
    assert body["stored"] is True and body["run_id"] >= 1
    assert body["summary"]["decision"] == decision and body["summary"]["route"] == route
    assert body["result"]["decision"]["coverage_decision"] == decision
    _assert_no_local_path(response.text)


def test_run_unknown_case(client: TestClient) -> None:
    assert client.post("/cases/CLM-NOPE/run").status_code == 404


# --- stored results ----------------------------------------------------------------------------


def test_read_endpoints_after_a_run(client: TestClient) -> None:
    client.post("/cases/CLM-SYN-001/run")
    client.post("/cases/CLM-SYN-001/run")
    client.post("/cases/CLM-SYN-004/run")

    listed = client.get("/claims").json()
    assert [r["claim_id"] for r in listed] == ["CLM-SYN-004", "CLM-SYN-001"]

    result = ClaimResult.model_validate(client.get("/claims/CLM-SYN-001").json())
    assert result.decision is not None and result.decision.eligible_amount_eur == 1550

    summary = client.get("/claims/CLM-SYN-001/summary").json()
    assert summary["eligible_amount_eur"] == 1550 and "C-05" in summary["citations"]

    store = client.get("/claims/CLM-SYN-001/evidence-store").json()
    assert store["claim_id"] == "CLM-SYN-001" and store["domain"] == "auto"

    trace = client.get("/claims/CLM-SYN-001/trace").json()
    assert trace["trace_id"] == summary["trace_id"]
    assert any(s["name"] == "agent.arbiter" for s in trace["steps"])

    letter = client.get("/claims/CLM-SYN-001/letter").json()
    assert letter["language"] == "fr" and "550" in letter["body"]

    runs = [StoredRun.model_validate(r) for r in client.get("/claims/CLM-SYN-001/runs").json()]
    assert len(runs) == 2 and runs[0].run_id > runs[1].run_id


@pytest.mark.parametrize(
    "suffix", ["", "/summary", "/trace", "/letter", "/evidence-store", "/runs"]
)
def test_unknown_claim_is_404(client: TestClient, suffix: str) -> None:
    assert client.get(f"/claims/CLM-NOPE{suffix}").status_code == 404


# --- new claims --------------------------------------------------------------------------------


def _sample_upload() -> tuple[dict[str, Any], list[tuple[str, tuple[str, bytes, str]]]]:
    raw = json.loads((SAMPLE / "claim.json").read_text(encoding="utf-8"))
    raw["claim_id"] = "CLM-UPLOAD-001"
    files = [
        ("files", (a["path"], (SAMPLE / a["path"]).read_bytes(), "application/octet-stream"))
        for a in raw["attachments"]
    ]
    return raw, files


def test_submit_claim_with_files(client: TestClient, tmp_path: Path) -> None:
    """A new sample-format claim with its files is processed like the dataset sample."""
    raw, files = _sample_upload()
    response = client.post("/claims", data={"claim": json.dumps(raw)}, files=files)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["summary"]["decision"] == "covered"
    assert body["summary"]["eligible_amount_eur"] == 1550
    _assert_no_local_path(response.text)
    uploads = list((tmp_path / "uploads").iterdir())
    assert len(uploads) == 1 and (uploads[0] / "repair-estimate.txt").is_file()


def test_submit_claim_without_its_estimate_goes_to_review(client: TestClient) -> None:
    """The listed estimate is not uploaded: it is reported missing and nothing is paid."""
    raw, files = _sample_upload()
    files = [f for f in files if f[1][0] != "repair-estimate.txt"]
    body = client.post("/claims", data={"claim": json.dumps(raw)}, files=files).json()
    assert body["summary"]["route"] == "human_review"
    assert "invalid_input" in body["summary"]["error_states"]


def test_submit_synthetic_format(client: TestClient) -> None:
    """Without an embedded policy, the policy id is looked up in policies.json."""
    raw = {
        "claim_id": "CLM-UPLOAD-002",
        "policy_id": "POL-SYN-AUTO-004",
        "incident": {
            "date": "2026-11-28",
            "type": "mechanical_failure",
            "description": "Engine failure.",
        },
        "attachments": [],
    }
    body = client.post("/claims", data={"claim": json.dumps(raw)}).json()
    assert body["summary"]["decision"] == "not_covered" and "C-02" in body["summary"]["clause_ids"]


def test_submit_invalid_json(client: TestClient) -> None:
    assert client.post("/claims", data={"claim": "{not json"}).status_code == 422
    assert client.post("/claims", data={"claim": "[1, 2]"}).status_code == 422


def test_submit_rejected_claim_is_422_with_errors(client: TestClient) -> None:
    """A claim that fails intake returns 422 with its explicit errors (and is stored)."""
    response = client.post("/claims", data={"claim": json.dumps({"claim_id": "CLM-BAD"})})
    assert response.status_code == 422
    body = response.json()
    assert body["summary"]["error_states"] == ["invalid_input"]
    assert body["stored"] is True
    assert client.get("/claims/CLM-BAD").status_code == 200


def test_too_many_files(client: TestClient) -> None:
    files = [("files", (f"f{i}.txt", b"x", "text/plain")) for i in range(11)]
    response = client.post("/claims", data={"claim": "{}"}, files=files)
    assert response.status_code == 413


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("../../etc/passwd", "passwd"),
        ("..\\..\\evil.txt", "evil.txt"),
        ("photo de face.jpg", "photo_de_face.jpg"),
        ("", "attachment-3"),
        ("...", "attachment-3"),
    ],
)
def test_safe_name(raw: str, expected: str) -> None:
    """Uploaded file names cannot escape the upload folder."""
    assert _safe_name(raw, 3) == expected


# --- storage failures --------------------------------------------------------------------------


class _BrokenRepository(ClaimRepository):
    """Repository whose every operation fails."""

    def __init__(self) -> None:  # no database at all
        pass

    def save(self, result: ClaimResult) -> StoredRun:
        raise StorageError("disk full")

    def latest(self, claim_id: str) -> ClaimResult | None:
        raise StorageError("disk full")

    def list_latest(self, limit: int = 100) -> list[StoredRun]:
        raise StorageError("disk full")


def test_storage_failure_never_changes_the_decision(
    tmp_path: Path, retriever: ContractRetriever
) -> None:
    settings = _settings(tmp_path)
    app = create_app(
        settings,
        pipeline=Pipeline(settings, retriever=retriever, image_agent=None),
        repository=_BrokenRepository(),
    )
    client = TestClient(app)
    response = client.post("/cases/CLM-SYN-001/run")
    assert response.status_code == 200
    assert response.json()["stored"] is False
    assert response.json()["summary"]["eligible_amount_eur"] == 1550
    assert client.get("/claims").status_code == 503
    assert client.get("/claims/CLM-SYN-001").status_code == 503
