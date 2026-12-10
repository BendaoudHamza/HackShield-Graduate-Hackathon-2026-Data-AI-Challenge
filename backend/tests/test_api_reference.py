"""Tests of the reference endpoints: policies and evaluation reports."""

from __future__ import annotations

from fastapi.testclient import TestClient

from vericlaim.api.main import create_app
from vericlaim.config import REPO_ROOT, Settings


def _client() -> TestClient:
    return TestClient(create_app(Settings(_env_file=None, llm_enabled=False)))  # type: ignore[call-arg]


def test_policies() -> None:
    body = _client().get("/policies").json()
    assert [p["policy_id"] for p in body] == [f"POL-SYN-AUTO-00{i}" for i in range(1, 5)]
    assert body[0]["deductible_eur"] == 300 and "collision_damage" in body[0]["coverage"]


def test_evaluation_reports_index_and_detail() -> None:
    client = _client()
    reports = {r["name"]: r for r in client.get("/evaluation/reports").json()}
    assert "eval-hidden-rules" in reports and "blind-eval-hidden-rules" in reports
    assert reports["blind-eval-hidden-rules"]["blind"] is True
    assert reports["blind-eval-hidden-rules"]["exact_match"] == 0.925
    detail = client.get("/evaluation/reports/eval-hidden-rules").json()
    assert detail["config"]["split"] == "hidden" and len(detail["outcomes"]) == 40
    assert REPO_ROOT.name not in client.get("/evaluation/reports").text


def test_unknown_or_unsafe_report_name_is_404() -> None:
    client = _client()
    assert client.get("/evaluation/reports/eval-nope").status_code == 404
    assert client.get("/evaluation/reports/..%2F..%2F.env").status_code == 404
    assert client.get("/evaluation/reports/README").status_code == 404
