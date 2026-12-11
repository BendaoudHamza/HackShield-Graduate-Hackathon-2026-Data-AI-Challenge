import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.main import app
from app.schemas.claim_evidence import ClaimEvidence
from app.schemas.claim_evidence import ClaimEvidenceInput
from app.schemas.consistency_audit import ConsistencyAuditInput
from app.services.consistency_audit import audit_consistency
from app.services.contract_reasoner import ContractReasoner
from app.services.fraud_analysis import analyze_fraud
from test_contract_reasoning import DATASET, _payload


def _audit_input(case: int) -> ConsistencyAuditInput:
    store = ClaimEvidenceInput.model_validate(_payload(case))
    return ConsistencyAuditInput(
        evidence_store=store,
        contract_reasoning=ContractReasoner.from_dataset(DATASET).reason(store),
        fraud_analysis=analyze_fraud(store),
    )


@pytest.mark.parametrize(
    ("case", "expected"),
    [(1, "consistent"), (2, "ambiguous"), (3, "inconsistent"), (4, "consistent")],
)
def test_audit_synthetic_cases(case, expected):
    result = audit_consistency(_audit_input(case), Settings(groq_api_key=""))
    assert result.consistency.status == expected
    assert result.requires_review == (expected != "consistent")
    assert result.llm_status == "disabled"
    if case == 3:
        assert {item.code for item in result.issue_details} == {
            "estimate_precedes_incident", "material_amount_gap",
        }
        assert all(item.evidence_ids == ["ev-declaration", "ev-estimate"] for item in result.issue_details)


def test_invalid_upstream_reference_prevents_accepting_contract_conclusion(monkeypatch):
    data = _audit_input(1)
    data.contract_reasoning.citations[0].evidence_ids.append("ev-invented")

    def fail_if_called(*args, **kwargs):
        pytest.fail("An invalid upstream reference should be handled before calling Groq")

    monkeypatch.setattr(httpx, "post", fail_if_called)
    result = audit_consistency(data, Settings(groq_api_key="test"))
    assert result.consistency.status == "inconsistent"
    assert result.requires_review
    assert result.llm_status == "skipped"
    assert result.issue_details[0].code == "citation_invalid"
    assert "ev-invented" not in result.issue_details[0].evidence_ids


@pytest.mark.parametrize(("case", "expected"), [(2, "ambiguous"), (4, "consistent")])
def test_inconclusive_material_is_not_sent_as_a_competing_account(case, expected, monkeypatch):
    data = _audit_input(case)
    if case == 2:
        data.evidence_store.evidences.append(ClaimEvidence(
            evidence_id="ev-front-image",
            source_type="image",
            claim="No notable damage is visible on the front bumper.",
            confidence=1,
            attributes={"severity": "none"},
        ))
    else:
        data.evidence_store.evidences[1].claim = "The estimate lists repairs to the left front door."

    def fail_if_called(*args, **kwargs):
        pytest.fail("The claim does not contain an eligible competing account")

    monkeypatch.setattr(httpx, "post", fail_if_called)
    result = audit_consistency(data, Settings(groq_api_key="test"))
    assert result.consistency.status == expected
    assert result.llm_status == "skipped"


def test_mechanical_exclusion_still_checks_an_explicit_collision_report(monkeypatch):
    data = _audit_input(4)
    evidence = data.evidence_store.evidences[1]
    evidence.claim = "The police report confirms a collision."
    evidence.attributes["incident_type"] = "collision"

    def mock_post(url, **kwargs):
        content = json.dumps({"findings": [{
            "severity": "contradiction",
            "description": "Le rapport signale une collision contrairement à la déclaration.",
            "excerpts": [
                {"evidence_id": "ev-declaration", "quote": "without a collision"},
                {"evidence_id": "ev-estimate", "quote": "confirms a collision"},
            ],
        }]})
        return httpx.Response(200, request=httpx.Request("POST", url), json={
            "choices": [{"message": {"content": content}}],
        })

    monkeypatch.setattr(httpx, "post", mock_post)
    result = audit_consistency(data, Settings(groq_api_key="test"))
    assert result.consistency.status == "inconsistent"
    assert result.llm_status == "applied"


def test_rejects_amount_higher_than_the_quote():
    data = _audit_input(1)
    data.contract_reasoning.eligible_amount_eur += 500
    result = audit_consistency(data, Settings(groq_api_key=""))
    assert result.consistency.status == "inconsistent"
    assert result.issue_details[0].code == "unsupported_eligible_amount"


@pytest.mark.parametrize(
    ("reply", "status", "llm_status"),
    [
        ("valid", "inconsistent", "applied"),
        ("invented_reference", "consistent", "rejected"),
        ("invented_quote", "consistent", "rejected"),
        ("outage", "consistent", "unavailable"),
    ],
)
def test_audit_route_groq_grounding_and_fallback(monkeypatch, reply, status, llm_status):
    data = _audit_input(1)
    data.evidence_store.evidences[0].attributes["incident_description"] = "Le véhicule a subi un choc arrière."
    data.evidence_store.evidences[2].claim = "L’image montre exclusivement un dommage avant."
    monkeypatch.setitem(app.dependency_overrides, get_settings, lambda: Settings(groq_api_key="test"))

    def mock_post(url, **kwargs):
        assert kwargs["json"]["response_format"]["json_schema"]["name"] == "consistency_audit"
        context = json.loads(kwargs["json"]["messages"][1]["content"])
        assert context["contract"]["coverage_decision"] == "covered"
        assert context["fraud"]["risk_level"] == "low"
        request = httpx.Request("POST", url)
        if reply == "outage":
            return httpx.Response(503, request=request)
        quote = "dommage arrière" if reply == "invented_quote" else "dommage avant"
        evidence_id = "ev-fake" if reply == "invented_reference" else "ev-damage"
        content = json.dumps({"findings": [{
            "severity": "contradiction",
            "description": "Les zones de choc arrière et avant se contredisent.",
            "excerpts": [
                {"evidence_id": "ev-declaration", "quote": "choc arrière"},
                {"evidence_id": evidence_id, "quote": quote},
            ],
        }]})
        return httpx.Response(200, request=request, json={"choices": [{"message": {"content": content}}]})

    monkeypatch.setattr(httpx, "post", mock_post)
    client = TestClient(app)
    response = client.post("/claims/consistency-audit", json=data.model_dump(mode="json"))
    assert response.status_code == 200
    result = response.json()
    assert result["consistency"]["status"] == status
    assert result["llm_status"] == llm_status
    if reply == "valid":
        assert result["issue_details"][0]["evidence_quotes"]["ev-damage"] == "dommage avant"
        assert result["requires_review"]


def test_audit_rejects_mixed_claims():
    payload = _audit_input(1).model_dump(mode="json")
    payload["fraud_analysis"]["claim_id"] = "another-claim"
    assert TestClient(app).post("/claims/consistency-audit", json=payload).status_code == 422
