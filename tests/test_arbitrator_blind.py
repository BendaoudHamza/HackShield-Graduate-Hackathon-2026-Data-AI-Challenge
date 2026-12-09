"""Proves Blind Arbitrator runs without raw files and rejects hallucinated citations."""

import json
import shutil
from pathlib import Path

import pytest

from vericlaim.arbitrator import BlindArbitrator, CitationValidator
from vericlaim.config import get_settings
from vericlaim.llm import LiteLLMClient
from vericlaim.rag import parse_contract_clauses
from vericlaim.schemas import (
    CoverageDecision,
    DecisionOutput,
    EvidenceStore,
    FraudRiskLevel,
    RouteDecision,
)


@pytest.mark.asyncio
async def test_blind_arbitrator_succeeds_when_raw_files_are_deleted(tmp_path: Path) -> None:
    """Minimal test from ARCHITECTURE.md: run arbitrator with raw files unavailable."""
    settings = get_settings().model_copy(update={"offline_mode": True})

    # Copy ONLY expected-evidence-store.json and contract, then delete a separate raw dir
    raw_dir = tmp_path / "raw_claim_files"
    raw_dir.mkdir()
    shutil.copy(settings.sample_claim_path, raw_dir / "claim.json")
    shutil.rmtree(raw_dir)
    assert not raw_dir.exists()

    expected_store_raw = json.loads(
        (settings.sample_claim_path.parent / "expected-evidence-store.json").read_text(
            encoding="utf-8"
        )
    )
    # Inject policy deductible attribute on existing contract evidence item
    expected_store_raw["evidences"][-1]["attributes"]["coverage"] = ["collision_damage"]
    expected_store_raw["evidences"][-1]["attributes"]["deductible_eur"] = 300.0
    store = EvidenceStore.model_validate(expected_store_raw)
    clauses = parse_contract_clauses(settings.default_contract_path)

    arb = BlindArbitrator(llm_client=LiteLLMClient(settings), settings=settings)
    decision, validation, _, _, err = await arb.arbitrate(store, clauses)

    assert err is None
    assert validation.valid is True
    assert decision.decision == CoverageDecision.COVERED
    assert decision.eligible_amount_eur == 1550.0
    assert "C-01" in decision.citations
    assert "C-05" in decision.citations
    assert all(
        cid in store.evidence_ids() or cid in {c.clause_id for c in clauses}
        for cid in decision.citations
    )


def test_citation_validator_explicitly_rejects_hallucinated_ids_and_bad_math() -> None:
    settings = get_settings()
    raw = json.loads(
        (settings.sample_claim_path.parent / "expected-evidence-store.json").read_text(
            encoding="utf-8"
        )
    )
    raw["evidences"][-1]["attributes"]["deductible_eur"] = 300.0
    store = EvidenceStore.model_validate(raw)
    clauses = parse_contract_clauses(settings.default_contract_path)
    validator = CitationValidator()

    bad_decision = DecisionOutput(
        claim_id="CLM-DEMO-001",
        decision=CoverageDecision.COVERED,
        route=RouteDecision.AUTOMATIC,
        fraud_score=0.12,
        fraud_risk=FraudRiskLevel.LOW,
        eligible_amount_eur=1850.0,  # Forgot 300 EUR deductible!
        citations=["ev-invented-id", "C-99"],
        confidence=0.9,
        needs_human_review=False,
        explanation="Test bad citation and math",
    )
    res = validator.validate(bad_decision, store, clauses)
    assert res.valid is False
    assert "ev-invented-id" in res.missing_evidence_ids
    assert "C-99" in res.missing_clause_ids
    assert any("incoherent" in err.lower() for err in res.grounding_errors)
