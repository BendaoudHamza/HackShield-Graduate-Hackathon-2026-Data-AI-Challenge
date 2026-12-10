import json
from pathlib import Path

from backend.evidence.models import (
    DecisionAssertion,
    DecisionResult,
    Evidence,
    EvidenceStore,
    SourceDescriptor,
    SourceType,
)
from backend.evidence.validators import validate_citations, validate_decision_citations


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_STORE = PROJECT_ROOT / "data" / "sample-claim" / "expected-evidence-store.json"


def store_with_clause() -> EvidenceStore:
    payload = json.loads(SAMPLE_STORE.read_text(encoding="utf-8"))
    store = EvidenceStore.model_validate(payload)
    contract_evidence = Evidence(
        evidence_id="ev-contract-c-01",
        source_type=SourceType.CONTRACT,
        source_ref="auto-policy-synthetic.md#C-01",
        claim="Clause C-01 covers collision damage under stated conditions.",
        confidence=1.0,
        attributes={"clause_id": "C-01"},
    )
    return store.model_copy(update={"evidences": [*store.evidences, contract_evidence]})


def registry() -> dict[str, SourceDescriptor]:
    clause_text = "Clause C-01 covers collision damage under stated conditions."
    return {
        "claim.json": SourceDescriptor(source_id="claim", source_type="form", source_ref_base="claim.json", allowed_locators=["/incident/date"]),
        "auto-policy-synthetic.md": SourceDescriptor(source_id="contract", source_type="contract", source_ref_base="auto-policy-synthetic.md", allowed_locators=["C-01"], trusted_content={"C-01": clause_text}),
    }


def test_known_evidence_and_retrieved_clause_are_accepted() -> None:
    store = store_with_clause()

    result = validate_citations(
        ["ev-form-incident-date", "C-01"],
        store,
        relevance_checks={"ev-form-incident-date": True, "C-01": True},
        source_registry=registry(),
    )

    assert result.valid is True
    assert result.relevance_valid is True


def test_clause_not_backed_by_contract_evidence_is_rejected() -> None:
    store = store_with_clause()

    result = validate_citations(["C-04"], store, source_registry=registry())

    assert result.valid is False
    assert result.invalid_citations == ["C-04"]


def test_invented_evidence_is_rejected() -> None:
    store = store_with_clause()

    result = validate_citations(["ev-invented-proof"], store, source_registry=registry())

    assert result.existence_valid is False
    assert "ev-invented-proof" in result.invalid_citations


def test_relevance_level_is_explicitly_unexecuted_when_not_supplied() -> None:
    result = validate_citations(["C-01"], store_with_clause(), source_registry=registry())

    assert result.valid is True
    assert result.relevance_valid is None


def test_nonempty_but_unregistered_source_is_rejected() -> None:
    result = validate_citations(["ev-form-incident-date"], store_with_clause(), source_registry={})
    assert result.provenance_valid is False


def test_decision_firewall_requires_each_citation_in_an_assertion() -> None:
    decision = DecisionResult(
        claim_id="CLM-TEST-001",
        decision="covered",
        route="automatic",
        citations=["ev-form-incident-date", "C-01"],
        confidence=0.9,
        needs_human_review=False,
        explanation="Test decision.",
        assertions=[
            DecisionAssertion(
                assertion_id="assert-test",
                text="Only the date is asserted.",
                evidence_ids=["ev-form-incident-date"],
            )
        ],
    )

    result = validate_decision_citations(decision, store_with_clause(), registry())

    assert result.valid is False
    assert result.relevance_valid is False
    assert result.invalid_citations == ["C-01"]
