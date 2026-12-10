"""Tests de bout en bout sur les 4 cas du jeu de donnees synthetique."""

import json

import pytest

from vericlaim.fraud import NOT_APPLICABLE_SIGNAL

from vericlaim.arbiter import validate_citations
from vericlaim.pipeline import process_claim, validate_store_schema

# (decision, route) attendus pour chaque dossier
EXPECTED = {
    "CLM-SYN-001": ("covered", "automatic"),
    "CLM-SYN-002": ("undetermined", "human_review"),
    "CLM-SYN-003": ("undetermined", "fraud_review"),
    "CLM-SYN-004": ("not_covered", "automatic"),
}


@pytest.fixture(scope="module")
def results(claims, policies, syn_dir) -> dict:
    """Decision et EvidenceStore de chaque dossier, calcules une seule fois."""
    return {cid: process_claim(claim, syn_dir, policies) for cid, claim in claims.items()}


@pytest.fixture(scope="module")
def expected_results(syn_dir) -> dict:
    donnees = json.loads((syn_dir / "expected-results.json").read_text(encoding="utf-8"))
    return {r["claim_id"]: r for r in donnees}


@pytest.mark.parametrize("claim_id", sorted(EXPECTED))
def test_decision_et_route(results, claim_id):
    decision, store = results[claim_id]
    assert (decision.decision, decision.route) == EXPECTED[claim_id]
    assert validate_citations(decision, store) == []
    validate_store_schema(store)


@pytest.mark.parametrize("claim_id", sorted(EXPECTED))
def test_citations_requises(results, expected_results, claim_id):
    decision, _ = results[claim_id]
    for citation in expected_results[claim_id]["required_citations"]:
        assert citation in decision.citations, f"{citation} absente de {decision.citations}"


def test_001_montant_eligible(results):
    decision, _ = results["CLM-SYN-001"]
    assert decision.eligible_amount_eur == 1550
    assert decision.fraud_risk == "low"


def test_002_revue_humaine(results):
    decision, _ = results["CLM-SYN-002"]
    assert decision.needs_human_review
    assert decision.fraud_risk != "high"


def test_003_signaux_de_fraude(results):
    decision, _ = results["CLM-SYN-003"]
    signaux = {s.code: s for s in decision.fraud_signals}
    for code in ("AMOUNT_MISMATCH", "DATE_ESTIMATE_BEFORE_INCIDENT"):
        assert code in signaux
        assert signaux[code].evidence_ids
    # Un risque de fraude ne doit jamais aboutir a un refus automatique
    assert decision.decision == "undetermined"


def test_004_exclusion_sans_revue_fraude(results):
    decision, store = results["CLM-SYN-004"]
    assert (decision.decision, decision.route) == ("not_covered", "automatic")
    assert "C-02" in decision.citations
    # Sinistre exclu : evaluation de fraude sans objet, signaux conserves
    assert decision.fraud_risk == "low"
    assert NOT_APPLICABLE_SIGNAL in store.fraud.signals
    assert decision.fraud_signals, "les signaux detectes doivent rester visibles"
