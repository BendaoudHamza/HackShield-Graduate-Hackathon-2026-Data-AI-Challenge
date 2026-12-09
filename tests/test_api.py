"""API endpoint tests for VeriClaim FastAPI backend."""

from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.main import app

client = TestClient(app)


def test_api_health() -> None:
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"


def test_api_list_cases() -> None:
    res = client.get("/api/cases")
    assert res.status_code == 200
    ids = [c["id"] for c in res.json()]
    assert "CLM-DEMO-001" in ids
    assert "CLM-SYN-001" in ids
    assert "CLM-SYN-004" in ids


def test_api_analyze_case_offline() -> None:
    res = client.post(
        "/api/analyze-case",
        json={"case_id": "CLM-SYN-001", "simulate_missing_file": False, "offline": True},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["decision"]["decision"] == "covered"
    assert body["decision"]["eligible_amount_eur"] == 1550.0
    assert body["citations_valid"] is True


def test_api_analyze_case_missing_perturbation() -> None:
    res = client.post(
        "/api/analyze-case",
        json={"case_id": "CLM-SYN-001", "simulate_missing_file": True, "offline": True},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["decision"]["needs_human_review"] is True
    assert body["decision"]["route"] == "human_review"
