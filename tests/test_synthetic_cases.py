"""Les 4 cas imposes par EVALUATOR_GUIDE.md / RESULTS_EXPECTATIONS.md."""

import pytest

from vericlaim import validator
from tests.conftest import DATASET, SAMPLE

CASES = ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"]


@pytest.mark.parametrize("cid", CASES)
def test_matches_expected_results(pipeline, expected, cid):
    d = pipeline.run_file(DATASET / "claims.json", cid).decision
    exp = expected[cid]
    assert d.decision == exp["coverage_decision"]
    assert d.route == exp["route"]
    assert d.fraud_risk == exp["fraud_risk"]
    assert set(exp["required_citations"]) <= set(d.citations)


@pytest.mark.parametrize("cid", CASES)
def test_every_citation_exists_and_store_matches_schema(pipeline, cid):
    res = pipeline.run_file(DATASET / "claims.json", cid)
    assert validator.schema_errors(res.evidence_store) == []
    assert validator.invalid_citations(res.decision, res.evidence_store, pipeline.retriever.ids()) == []
    assert res.decision.status != "citation_invalid"
    assert all(r.citations for r in res.decision.reasons)


def test_syn001_deductible_applied(pipeline):
    d = pipeline.run_file(DATASET / "claims.json", "CLM-SYN-001").decision
    assert d.eligible_amount_eur == 1550  # 1850 - 300 (C-05)
    assert d.needs_human_review is False
    assert d.fraud_score < 0.3


def test_syn002_does_not_invent_conclusion(pipeline):
    d = pipeline.run_file(DATASET / "claims.json", "CLM-SYN-002").decision
    assert d.eligible_amount_eur is None
    assert d.needs_human_review
    assert "C-04" not in d.citations  # piece manquante != fraude


def test_syn003_flags_contradictions_without_accusation(pipeline):
    res = pipeline.run_file(DATASET / "claims.json", "CLM-SYN-003")
    d = res.decision
    assert res.evidence_store.consistency.status == "inconsistent"
    codes = {s.code for s in res.evidence_store.fraud.detailed_signals}
    assert {"estimate_before_incident", "amount_mismatch"} <= codes
    assert d.decision == "undetermined"  # pas de refus automatique pour suspicion
    assert "ne prouvent pas" in " ".join(r.text for r in d.reasons)


def test_syn004_exclusion_cited(pipeline):
    d = pipeline.run_file(DATASET / "claims.json", "CLM-SYN-004").decision
    assert d.decision == "not_covered" and "C-02" in d.citations
    assert d.eligible_amount_eur is None


def test_sample_claim_multimodal(pipeline):
    res = pipeline.run_file(SAMPLE / "claim.json")
    sources = {e.source_type for e in res.evidence_store.evidences}
    assert {"form", "image", "pdf", "contract"} <= sources
    assert res.decision.decision == "covered"
    assert res.decision.eligible_amount_eur == 1550
    # periode de validite absente du dossier de demo : pas d'affirmation non prouvee
    assert res.decision.route == "human_review"
