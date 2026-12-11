import json as json_lib
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.main import app
from app.schemas.contract_reasoning import ContractReasoningInput
from app.services.contract_reasoner import ContractReasoner
from app.services.contract_retrieval import ContractIndex

DATASET = Path(__file__).resolve().parents[2] / "data" / "synthetic-dataset"


def _evidence(name: str, source_type: str, **attributes: object) -> dict:
    return {
        "evidence_id": f"ev-{name}",
        "source_type": source_type,
        "claim": name,
        "confidence": 1,
        "attributes": attributes,
    }


def _payload(claim_number: int) -> dict:
    claim = json_lib.loads((DATASET / "claims.json").read_text(encoding="utf-8"))[claim_number - 1]
    incident = claim["incident"]
    observations = [_evidence(
        "declaration", "form", policy_id=claim["policy_id"],
        incident_type=incident["type"], incident_date=incident["date"],
        incident_description=incident["description"], damage_side="lateral",
        collision_reported=incident["type"] == "collision",
        estimated_amount_eur=claim["estimated_amount_eur"],
    )]
    # Fixtures model the structured output of extraction, which is a separate stage.
    if claim_number != 2:
        observations.append(_evidence(
            "estimate", "pdf", amount_eur=1850, estimate_date="2026-11-18",
        ))
    if claim_number in (1, 3):
        observations.append(_evidence("damage", "image", damage_side="left"))
    return {"claim_id": claim["claim_id"], "domain": "auto", "evidences": observations}


@pytest.mark.parametrize(
    ("number", "decision", "clauses"),
    [
        (1, "covered", ["C-01", "C-05"]),
        (2, "undetermined", ["C-03"]),
        (3, "undetermined", ["C-01", "C-04"]),
        (4, "not_covered", ["C-02"]),
    ],
)
def test_contract_reasoning_on_synthetic_cases(number, decision, clauses):
    reasoner = ContractReasoner.from_dataset(DATASET)
    data = ContractReasoningInput.model_validate(_payload(number))
    result = reasoner.reason(data)
    assert result.coverage_decision == decision
    assert result.eligible_amount_eur == (Decimal("1550") if number == 1 else None)
    assert [citation.clause_id for citation in result.citations] == clauses
    for citation in result.citations:
        assert citation.quote == reasoner.index.clauses[citation.clause_id].text
        assert citation.evidence_ids
        assert set(citation.evidence_ids) <= {item.evidence_id for item in data.evidences}
    if number == 1:
        assert result.citations[1].evidence_ids == ["ev-declaration", "ev-estimate"]


def test_retrieval_matches_french_concepts_with_english_clauses():
    reasoner = ContractReasoner.from_dataset(DATASET)
    assert reasoner.index.search("panne moteur", limit=1)[0].clause_id == "C-02"
    assert reasoner.index.search("deductible", limit=1)[0].clause_id == "C-05"
    assert reasoner.index.search("ornithology") == []


def test_missing_required_clause_rejects_conclusion():
    original = ContractReasoner.from_dataset(DATASET)
    markdown = (DATASET / "contracts" / "auto-policy-synthetic.md").read_text(encoding="utf-8")
    modified = ContractIndex(markdown.split("## Clause C-05", 1)[0])
    result = ContractReasoner(modified, list(original.policies.values())).reason(
        ContractReasoningInput.model_validate(_payload(1)),
    )
    assert result.coverage_decision == "undetermined"
    assert result.reason == "citation_invalid"
    assert result.citations == []
    assert result.eligible_amount_eur is None


def test_citation_quotes_the_markdown_clause():
    original = ContractReasoner.from_dataset(DATASET)
    markdown = (DATASET / "contracts" / "auto-policy-synthetic.md").read_text(encoding="utf-8")
    quote = "Subtract the policy deductible from the eligible repair amount for a covered claim."
    modified = ContractIndex(markdown.replace(original.index.clauses["C-05"].text, quote))
    result = ContractReasoner(modified, list(original.policies.values())).reason(
        ContractReasoningInput.model_validate(_payload(1)),
    )
    assert result.coverage_decision == "covered"
    assert result.citations[1].quote == quote


def test_conflicting_document_amounts_do_not_produce_payment():
    payload = _payload(1)
    payload["evidences"].append(_evidence("another-estimate", "pdf", amount_eur=3200))
    result = ContractReasoner.from_dataset(DATASET).reason(
        ContractReasoningInput.model_validate(payload),
    )
    assert result.coverage_decision == "undetermined"
    assert result.eligible_amount_eur is None


def test_separate_date_and_amount_require_the_same_document():
    payload = _payload(1)
    estimate = payload["evidences"][1]
    del estimate["attributes"]["estimate_date"]
    estimate["source_ref"] = "estimate.txt#amount"
    date = _evidence("estimate-date", "pdf", estimate_date="2026-11-18")
    date["source_ref"] = "other.txt#date"
    payload["evidences"].append(date)
    reasoner = ContractReasoner.from_dataset(DATASET)
    assert reasoner.reason(ContractReasoningInput.model_validate(payload)).coverage_decision == "undetermined"

    date["source_ref"] = "estimate.txt#date"
    result = reasoner.reason(ContractReasoningInput.model_validate(payload))
    assert result.coverage_decision == "covered"
    assert result.citations[1].evidence_ids == ["ev-declaration", "ev-estimate", "ev-estimate-date"]


def test_contract_reasoning_api(monkeypatch):
    payload = _payload(1)
    settings = Settings(data_dir=DATASET.parent, groq_api_key="")
    monkeypatch.setitem(app.dependency_overrides, get_settings, lambda: settings)
    client = TestClient(app)
    response = client.post("/claims/contract-reasoning", json=payload)
    assert response.status_code == 200
    assert response.json()["coverage_decision"] == "covered"
    assert response.json()["explanation_source"] == "local"
    assert Decimal(response.json()["eligible_amount_eur"]) == Decimal("1550")

    payload["evidences"].append(deepcopy(payload["evidences"][0]))
    assert client.post("/claims/contract-reasoning", json=payload).status_code == 422


@pytest.mark.parametrize("groq_response", ["valid", "invented_citation", "unavailable"])
def test_optional_groq_explanation(monkeypatch, groq_response):
    settings = Settings(data_dir=DATASET.parent, groq_api_key="test-key")
    monkeypatch.setitem(app.dependency_overrides, get_settings, lambda: settings)

    def groq_post(url, *, headers, timeout, json):
        assert url == "https://api.groq.com/openai/v1/chat/completions"
        assert headers["Authorization"] == "Bearer test-key"
        assert timeout == settings.http_timeout
        assert json["model"] == settings.groq_model
        assert json["response_format"]["json_schema"]["strict"]
        request = httpx.Request("POST", url)
        if groq_response == "unavailable":
            return httpx.Response(503, request=request)
        context = json_lib.loads(json["messages"][1]["content"])
        references = [
            {"clause_id": item["clause_id"], "evidence_ids": item["evidence_ids"]}
            for item in context["contract_result"]["citations"]
        ]
        if groq_response == "invented_citation":
            references[0]["evidence_ids"] = ["ev-invented"]
        content = json_lib.dumps({
            "explanation": "Collision couverte, avec application de la franchise.",
            "citations": references,
        })
        return httpx.Response(200, request=request, json={
            "choices": [{"message": {"content": content}}],
        })

    monkeypatch.setattr(httpx, "post", groq_post)
    response = TestClient(app).post("/claims/contract-reasoning", json=_payload(1))
    assert response.status_code == 200
    result = response.json()
    assert result["coverage_decision"] == "covered"
    assert Decimal(result["eligible_amount_eur"]) == Decimal("1550")
    assert [citation["clause_id"] for citation in result["citations"]] == ["C-01", "C-05"]
    if groq_response == "valid":
        assert result["explanation_source"] == "groq"
        assert result["explanation"] == "Collision couverte, avec application de la franchise."
    else:
        assert result["explanation_source"] == "local"
