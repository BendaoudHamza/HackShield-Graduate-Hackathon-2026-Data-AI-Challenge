"""The 4 cases of data/synthetic-dataset, checked against expected-results.json (EVALUATOR_GUIDE.md)."""

import json

import jsonschema
import pytest

from tests.conftest import ROOT, kit_labels

LABELS = kit_labels()
OFFICIAL_SCHEMA = json.loads((ROOT / "contracts" / "evidence-store.schema.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("claim_id", sorted(LABELS))
def test_decision_route_risk_and_citations(kit_results, claim_id):
    label, res = LABELS[claim_id], kit_results[claim_id]
    d = res.decision
    assert d.decision == label["coverage_decision"]
    assert d.route == label["route"]
    assert d.fraud_risk == label["fraud_risk"]
    assert set(label["required_citations"]) <= set(d.citations)
    assert d.needs_human_review == (label["route"] != "automatic")


@pytest.mark.parametrize("claim_id", sorted(LABELS))
def test_every_decision_has_valid_citations(kit_results, claim_id):
    res = kit_results[claim_id]
    assert res.validation.valid, res.validation.errors
    assert all(c in res.store.ids() or c in res.store.clause_ids() for c in res.decision.citations)
    assert all(r.evidence_ids for r in res.decision.reasons)


@pytest.mark.parametrize("claim_id", sorted(LABELS))
def test_store_matches_official_schema(kit_results, claim_id):
    jsonschema.validate(kit_results[claim_id].store.model_dump(mode="json"), OFFICIAL_SCHEMA)


def test_syn001_deductible_applied(kit_results):
    d = kit_results["CLM-SYN-001"].decision
    assert d.eligible_amount_eur == 1550
    assert {"ev-quote-amount", "ev-policy-deductible", "ev-form-incident-date"} <= set(d.citations)


def test_syn002_missing_evidence_is_not_fraud(kit_results):
    res = kit_results["CLM-SYN-002"]
    assert res.store.fraud.assessable is False
    assert not res.store.fraud.signal_details
    assert "fraud" not in res.decision.route


def test_syn003_contradictions_flagged_without_accusation(kit_results):
    res = kit_results["CLM-SYN-003"]
    sigs = {s.signal_id for s in res.store.fraud.signal_details}
    assert {"quote_predates_incident", "amount_inflation"} <= sigs
    assert res.store.consistency.status == "inconsistent"
    assert res.decision.decision == "undetermined"
    assert "not a finding of fraud" in res.decision.explanation


def test_syn004_exclusion_first_and_unrelated_quote_ignored(kit_results):
    res = kit_results["CLM-SYN-004"]
    assert res.decision.reasons[0].rule_id.startswith("R2")
    assert not res.store.fraud.signal_details  # quote predates incident but is unrelated -> no fraud signal
    rel = res.store.get("ev-audit-relevance-quote")
    assert rel is not None and rel.attributes["relevant"] is False


def test_svg_is_not_presented_as_vision(kit_results):
    for res in kit_results.values():
        for e in res.store.by_source("image"):
            assert e.method == "svg_annotation" and e.confidence <= 0.7
            assert "not computer vision" in e.claim
