import asyncio
import json
from pathlib import Path

import jsonschema
import pytest
from pydantic import ValidationError

from claimshield.agents import AgentRequest, AgentResult, extract_for_request
from claimshield.decisions import Decision
from claimshield.models import EvidenceStore

ROOT = Path(__file__).resolve().parents[2]


def load(name):
    return json.loads((ROOT / "fixtures" / name).read_text())


def test_mock_agent_and_portable_store():
    store = EvidenceStore.model_validate(load("phase1-store.json"))
    jsonschema.validate(store.model_dump(exclude_none=True),
                        json.loads((ROOT / "contracts/evidence-store.schema.json").read_text()))
    result = AgentResult.model_validate(load("phase1-agent.json"))

    class MockVision:
        async def extract(self, request):
            return result

    request = AgentRequest(claim_id=store.claim_id, asset_id="photo", source_type="image", source_ref="damage.jpg")
    assert asyncio.run(extract_for_request(MockVision(), request)) == result
    with pytest.raises(ValueError, match="asset source mismatch"):
        asyncio.run(extract_for_request(MockVision(), request.model_copy(update={"source_ref": "other.jpg"})))


@pytest.mark.parametrize("field,value", [
    ("repair_amount_eur", "10"), ("incident_date", "yesterday"), ("bbox", [0.5, 0.1, 0.2, 1]),
])
def test_normalized_values(field, value):
    body = load("phase1-agent.json")
    body["evidences"][0]["attributes"].update(field=field, value=value)
    with pytest.raises(ValidationError):
        AgentResult.model_validate(body)


def test_decision_claim_and_clause_scope():
    store = EvidenceStore.model_validate(load("phase1-store.json"))
    decision = Decision(
        claim_id=store.claim_id, decision="undetermined", route="human_review", fraud_score=None,
        fraud_signals=[], confidence=None, evidence_completeness=None, needs_human_review=True,
        financials=dict(repair_amount_eur=None, deductible_eur=None, eligible_amount_eur=None),
        citations=[store.evidences[0].evidence_id], applicable_clauses=[],
        explanation="Incident date reported. Coverage requires review.", missing_documents=[],
        recommended_actions=[], counterfactuals=[],
    )
    decision.validate_citations(store)
    with pytest.raises(ValueError, match="citation_invalid"):
        decision.model_copy(update={"claim_id": "other"}).validate_citations(store)
    with pytest.raises(ValueError, match="citation_invalid"):
        decision.model_copy(update={"applicable_clauses": ["C-01"]}).validate_citations(store)


def test_dangling_fraud_signal_rejected():
    body = load("phase1-store.json")
    body["fraud"].update(signals=["sig-1"], signal_details=[dict(
        signal_id="sig-1", type="amount_mismatch", severity="high", score_contribution=.2,
        description="Amounts differ", evidence_ids=["ev-missing"])])
    with pytest.raises(ValidationError, match="citation_invalid"):
        EvidenceStore.model_validate(body)
