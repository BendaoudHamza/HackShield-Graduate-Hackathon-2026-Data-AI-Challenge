import pytest
from fastapi.testclient import TestClient

from app.clients import groq_fraud_client
from app.core.config import Settings, get_settings
from app.main import app
from app.schemas.claim_evidence import ClaimEvidenceInput
from app.services.fraud_analysis import analyze_fraud
from test_contract_reasoning import _payload


@pytest.mark.parametrize(
    ("case", "risk", "score"),
    [(1, "low", 0), (2, "unknown", None), (3, "high", 0.80), (4, "low", 0)],
)
def test_fraud_reference_cases(case, risk, score):
    data = ClaimEvidenceInput.model_validate(_payload(case))
    result = analyze_fraud(data)
    assert (result.risk_level, result.score) == (risk, score)
    if case == 2:
        assert result.unavailable_checks == ["estimate_chronology", "estimate_amount_comparison"]
    if case == 3:
        assert [item.code for item in result.signals] == [
            "estimate_precedes_incident", "material_amount_gap",
        ]
        assert all(item.evidence_ids == ["ev-declaration", "ev-estimate"] for item in result.signals)


@pytest.mark.parametrize("observed_id", ["ev-damage", "ev-invented"])
def test_groq_fraud_signal_is_grounded_and_does_not_change_score(monkeypatch, observed_id):
    monkeypatch.setitem(app.dependency_overrides, get_settings, lambda: Settings(groq_api_key="test"))

    def fake_groq(settings, name, schema, instructions, context):
        assert name == "fraud_location_comparison"
        assert context["declared"]["evidence_id"] == "ev-declaration"
        return schema(
            conflict=True, explanation="Les zones déclarée et observée diffèrent.",
            evidence_ids=["ev-declaration", observed_id],
        )

    monkeypatch.setattr(groq_fraud_client, "request_groq_json", fake_groq)
    payload = _payload(1)
    payload["evidences"][0]["attributes"]["incident_description"] = "Choc à l’arrière."
    response = TestClient(app).post("/claims/fraud-analysis", json=payload)
    assert response.status_code == 200
    result = response.json()
    assert result["score"] == 0
    if observed_id == "ev-damage":
        assert result["signals"][0]["source"] == "groq"
        assert result["signals"][0]["evidence_ids"] == ["ev-declaration", "ev-damage"]
    else:
        assert result["signals"] == []
