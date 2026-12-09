"""End-to-end tests on CLM-DEMO-001 and mandatory CLM-SYN-001..004 cases."""

import json

import pytest

from vericlaim.config import get_settings
from vericlaim.ingestion import load_claim_file, load_synthetic_dataset
from vericlaim.orchestrator import VeriClaimOrchestrator
from vericlaim.schemas import CoverageDecision, RouteDecision, validate_against_contract_schema


@pytest.mark.asyncio
async def test_demo_claim_end_to_end() -> None:
    settings = get_settings().model_copy(update={"offline_mode": True})
    bundle = load_claim_file(settings.sample_claim_path, settings)
    orchestrator = VeriClaimOrchestrator(settings=settings, persist=False)

    res = await orchestrator.process_bundle(bundle)
    assert res.evidence_store is not None
    validate_against_contract_schema(res.evidence_store, settings.schema_path)
    assert res.decision.decision == CoverageDecision.COVERED
    assert res.decision.route == RouteDecision.AUTOMATIC
    assert res.decision.eligible_amount_eur == 1550.0
    assert res.citation_validation is not None
    assert res.citation_validation.valid is True
    assert "C-01" in res.decision.citations
    assert "C-05" in res.decision.citations


@pytest.mark.asyncio
async def test_mandatory_four_synthetic_cases_match_expected_results() -> None:
    settings = get_settings().model_copy(update={"offline_mode": True})
    bundles = load_synthetic_dataset(settings.synthetic_dir)
    expected_list = json.loads(
        (settings.synthetic_dir / "expected-results.json").read_text(encoding="utf-8")
    )
    expected_by_id = {item["claim_id"]: item for item in expected_list}

    orchestrator = VeriClaimOrchestrator(settings=settings, persist=False)
    for bundle in bundles:
        res = await orchestrator.process_bundle(bundle)
        exp = expected_by_id[bundle.claim_id]

        assert res.evidence_store is not None
        validate_against_contract_schema(res.evidence_store, settings.schema_path)
        assert res.decision.decision.value == exp["coverage_decision"]
        assert res.decision.route.value == exp["route"]
        assert res.decision.fraud_risk.value == exp["fraud_risk"]
        assert res.citation_validation is not None
        assert res.citation_validation.valid is True
        for req_cit in exp["required_citations"]:
            assert req_cit in res.decision.citations
        if bundle.claim_id == "CLM-SYN-001":
            assert res.decision.eligible_amount_eur == 1550.0
