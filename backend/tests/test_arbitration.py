import json
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.clients import groq_json
from app.core.config import Settings, get_settings
from app.main import app
from app.schemas.arbitration import ArbitrationEvidenceStore
from app.services.arbitration import arbitrate
from app.services.consistency_audit import audit_consistency
from test_consistency_audit import _audit_input


def _store(case: int) -> ArbitrationEvidenceStore:
    data = _audit_input(case)
    audit = audit_consistency(data, Settings(groq_api_key=""))
    return ArbitrationEvidenceStore.from_steps(
        data.evidence_store, data.contract_reasoning, data.fraud_analysis, audit,
    )


@pytest.mark.parametrize(
    ("case", "decision", "route", "clauses"),
    [
        (1, "covered", "automatic", {"C-01", "C-05"}),
        (2, "undetermined", "human_review", {"C-03"}),
        (3, "undetermined", "fraud_review", {"C-01", "C-04"}),
        (4, "not_covered", "automatic", {"C-02"}),
    ],
)
def test_arbitration_synthetic_cases(case, decision, route, clauses, monkeypatch):
    store = _store(case)
    settings = Settings(groq_api_key="")

    def fail_open(*args, **kwargs):
        pytest.fail("The arbiter must not open files after receiving its EvidenceStore")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", fail_open)
        result = arbitrate(store, settings)
    assert (result.decision, result.route) == (decision, route)
    assert set(result.citations).intersection({"C-01", "C-02", "C-03", "C-04", "C-05"}) == clauses
    assert result.needs_human_review == (route != "automatic")
    assert result.eligible_amount_eur == (Decimal("1550") if case == 1 else None)


def test_invalid_upstream_citation_blocks_automatic_route():
    store = _store(1)
    store.contract_reasoning.citations[0].evidence_ids.append("ev-missing")
    result = arbitrate(store, Settings(groq_api_key="test"))
    assert result.route == "human_review"
    assert result.decision == "undetermined"
    assert result.llm_status == "skipped"
    assert "ev-missing" not in result.citations
    assert "C-01" not in result.citations


def test_low_evidence_confidence_requires_review():
    store = _store(1)
    store.evidences[1].confidence = 0.40
    result = arbitrate(store, Settings(groq_api_key=""))
    assert result.route == "human_review"
    assert result.decision == "undetermined"


@pytest.mark.parametrize(
    ("replies", "expected_status", "expected_route"),
    [
        (["valid"], "accepted", "automatic"),
        (["invented", "valid"], "accepted", "automatic"),
        (["invented", "invented"], "rejected", "human_review"),
        (["wrong_route", "wrong_route"], "rejected", "human_review"),
        (["unavailable", "unavailable"], "unavailable", "human_review"),
    ],
)
def test_llm_arbitration_retries_and_preserves_validated_fields(
    replies, expected_status, expected_route, monkeypatch,
):
    payload = _store(1).model_dump(mode="json")
    payload["evidences"][0]["source_ref"] = "/private/raw-claims/form.json"
    attempts = iter(replies)
    monkeypatch.setitem(app.dependency_overrides, get_settings, lambda: Settings(groq_api_key="test"))

    def mock_post(url, **kwargs):
        reply = next(attempts)
        request = httpx.Request("POST", url)
        if reply == "unavailable":
            return httpx.Response(503, request=request)
        context = json.loads(kwargs["json"]["messages"][1]["content"])
        assert kwargs["json"]["response_format"]["json_schema"]["name"] == "blind_arbitration"
        assert "/private/raw-claims" not in kwargs["json"]["messages"][1]["content"]
        proposal = {
            "decision": "covered", "route": "automatic",
            "citations": context["constraints"]["citations"],
            "explanation": "La collision est couverte selon les citations fournies.",
        }
        if reply == "invented":
            proposal["citations"].append("ev-invented")
        if reply == "wrong_route":
            proposal["route"] = "fraud_review"
        return httpx.Response(200, request=request, json={
            "choices": [{"message": {"content": json.dumps(proposal)}}],
        })

    monkeypatch.setattr(groq_json.httpx, "post", mock_post)
    response = TestClient(app).post("/claims/arbitration", json=payload)
    assert response.status_code == 200
    result = response.json()
    assert result["llm_status"] == expected_status
    assert result["route"] == expected_route
    assert "ev-invented" not in result["citations"]
    if expected_route == "automatic":
        assert Decimal(result["eligible_amount_eur"]) == Decimal("1550")
    else:
        assert result["decision"] == "undetermined"
        assert result["eligible_amount_eur"] is None


def test_arbitration_route_rejects_raw_attachments():
    payload = _store(1).model_dump(mode="json")
    payload["attachments"] = [{"path": "estimate.pdf"}]
    assert TestClient(app).post("/claims/arbitration", json=payload).status_code == 422
