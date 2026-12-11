"""Each line of the routing table on hand-built EvidenceStores (plan section 4, spec 003): first match wins."""

from __future__ import annotations

import pytest

from conftest import CLAUSES, claim_records, ev, store_of
from vericlaim.arbiter import decide


def decision(records, clauses=CLAUSES):
    return decide(store_of(records), clauses, contract_version=1)


def clauses_of(record) -> list[str]:
    return [c for c in record.citations if c.startswith("C-")]


def without(records, *ids):
    return [r for r in records if r.evidence_id not in ids]


def test_rule_7_covered_minus_the_deductible():
    record = decision(claim_records())
    assert (record.rule, record.decision, record.route, record.eligible_amount_eur) == (7, "covered", "automatic", 1550)
    assert (record.fraud_risk, record.needs_human_review, record.error_state) == ("low", False, None)
    assert clauses_of(record) == ["C-01", "C-05"]
    assert {"ev-form-incident-date", "ev-pdf-estimate-amount", "ev-policy-deductible"} <= set(record.citations)
    assert record.confidence == 0.9  # the damage image, the weakest cited record
    assert record.explanation.endswith("minus the deductible of 300.00 EUR: 1,550.00 EUR.")


def test_rule_7_pays_the_lower_amount_and_never_less_than_zero():
    assert decision(claim_records(claimed=1200)).eligible_amount_eur == 900
    assert decision(claim_records(claimed=200, estimate=200)).eligible_amount_eur == 0


@pytest.mark.parametrize("failure", [ev("ev-form-invalid-input", errors=[]), ev("ev-policy-not-found", "contract")])
def test_rule_1_an_unusable_claim_or_policy(failure):
    records = [failure] + without(claim_records(), "ev-policy-coverage", "ev-policy-dates")
    record = decision(records)
    assert (record.rule, record.decision, record.route, record.error_state) == (1, "undetermined", "human_review",
                                                                                "invalid_input")
    assert record.citations == [failure.evidence_id] and record.fraud_risk == "unknown"


def test_rule_1_with_no_record_at_all_still_cites_a_clause():
    record = decision([])
    assert (record.rule, record.citations) == (1, ["C-03"])


def test_rule_2_outside_the_policy_dates_wins_over_missing_documents():
    records = without(claim_records(start="2026-12-01"), "ev-pdf-estimate-amount") + [ev("ev-missing-estimate")]
    record = decision(records)
    assert (record.rule, record.decision, record.route) == (2, "not_covered", "automatic")
    assert clauses_of(record) == ["C-01"] and record.eligible_amount_eur is None


def test_rule_3_mechanical_failure_is_excluded_and_its_signals_are_not_weighed():
    """CLM-SYN-004: its estimate is dated before the incident and was sent before (spec 003, D1)."""
    records = claim_records(kind="mechanical_failure", incident="2026-11-28", coverage=["third_party_liability"]) + [
        ev("ev-form-attachment-1-reused", other_claim_id="CLM-SYN-001")]
    store = store_of(records)
    assert store.fraud.score == 0.76  # found, but nothing is paid
    record = decide(store, CLAUSES)
    assert (record.rule, record.decision, record.route, record.fraud_risk) == (3, "not_covered", "automatic", "low")
    assert (clauses_of(record), record.fraud_score, record.fraud_signals) == (["C-02"], 0.0, [])
    assert "2 review signal(s) found in the evidence are not weighed" in record.explanation


def test_rule_3_a_collision_without_the_collision_guarantee():
    record = decision(claim_records(coverage=["third_party_liability"]))
    assert (record.rule, record.decision, clauses_of(record)) == (3, "not_covered", ["C-01"])


def test_rule_4_a_missing_estimate_and_a_photo_without_damage():
    """CLM-SYN-002."""
    records = claim_records(estimate=None, damage=None) + [
        ev("ev-missing-estimate", document="repair_estimate", low_quality_files=[]),
        ev("ev-image-front-bumper-clear", "image", 0.5, level="clear")]
    record = decision(records)
    assert (record.rule, record.decision, record.route, record.fraud_risk) == (4, "undetermined", "human_review",
                                                                               "unknown")
    assert clauses_of(record) == ["C-03"] and record.error_state is None
    assert {"ev-missing-estimate", "ev-image-front-bumper-clear"} <= set(record.citations)
    assert "No image shows damage." in record.explanation


def test_rule_4_an_unreadable_document_or_a_photo_too_poor_to_use():
    unreadable = claim_records(estimate=None) + [
        ev("ev-pdf-repair-estimate-unreadable", "pdf", error_state="extraction_failed")]
    assert (decision(unreadable).rule, decision(unreadable).error_state) == (4, "extraction_failed")
    poor = claim_records(damage=None) + [ev("ev-missing-damage-image", low_quality_files=["a/photo.jpg"])]
    assert (decision(poor).rule, decision(poor).error_state) == (4, "low_quality")


def test_rule_4_when_the_estimate_was_not_read_yet():
    record = decision(claim_records(estimate=None))
    assert record.rule == 4 and "No amount could be read from a repair estimate." in record.explanation


def test_rule_5_contradictions_go_to_review_without_accusing_anyone():
    """CLM-SYN-003."""
    records = claim_records(incident="2026-11-25", claimed=9800, start="2026-06-01", deductible=750) + [
        ev("ev-form-attachment-2-reused", other_claim_id="CLM-SYN-001")]
    record = decision(records)
    assert (record.rule, record.decision, record.route, record.fraud_risk) == (5, "undetermined", "fraud_review",
                                                                               "high")
    assert (record.fraud_score, len(record.fraud_signals), clauses_of(record)) == (0.88, 3, ["C-01", "C-04"])
    assert "ev-form-attachment-2-reused" in record.citations
    assert "nobody is accused" in record.explanation and "fraud" not in record.explanation.lower()


def test_rule_5_also_when_a_document_contradicts_the_declared_date():
    records = claim_records(incident="2026-11-24", estimate_date="2026-11-26") + [
        ev("ev-pdf-estimate-incident-date", "pdf", 0.95, incident_date="2026-11-17", document_type="repair_estimate")]
    record = decision(records)
    assert (record.rule, record.route, record.fraud_risk) == (5, "fraud_review", "low")
    assert "ev-pdf-estimate-incident-date" in record.citations


@pytest.mark.parametrize(("records", "reason"), [
    (claim_records(kind="theft", damage=None), "no clause of the general conditions describes a theft claim"),
    (claim_records(currency="MAD"), "the repair estimate is not in EUR (MAD)"),
    (claim_records(claimed=12000, estimate=12000), "the claimed amount is above 10,000.00 EUR"),
    (claim_records(damage=0.3), "has confidence 0.3, below 0.5"),
])
def test_rule_6_a_person_decides(records, reason):
    record = decision(records)
    assert (record.rule, record.decision, record.route, record.error_state) == (6, "undetermined", "human_review",
                                                                                "needs_human_review")
    assert reason in record.explanation and record.eligible_amount_eur is None


def test_rule_6_two_estimates_that_disagree():
    second = ev("ev-pdf-estimate-2-amount", "pdf", 0.95, amount_incl_tax=2400.0, currency="EUR", amount_eur=2400.0,
                document_type="repair_estimate")
    record = decision(claim_records() + [second])
    assert record.rule == 6 and "different totals: 1,850.00 EUR, 2,400.00 EUR" in record.explanation


def test_a_clause_missing_from_the_general_conditions_is_never_cited():
    record = decision(claim_records(), clauses={"C-01"})
    assert clauses_of(record) == ["C-01"]


def test_no_explanation_speaks_of_fraud():
    cases = [claim_records(), claim_records(kind="mechanical_failure", coverage=["third_party_liability"]),
             claim_records(incident="2026-11-25", claimed=9800), claim_records(estimate=None), []]
    for records in cases:
        text = decision(records).explanation.lower()
        assert "fraud" not in text, text


def test_rule_6_a_document_hiding_text_is_checked_by_a_person():
    """Agreed on 11 Dec: an estimate with text nobody can see on the page (a second total) goes to a person, who is
    told what is hidden.
    """
    records = [e.model_copy(update={"attributes": {**e.attributes, "hidden_text": "'Total TTC : 99 999,00 EUR'"}})
               if e.evidence_id.startswith("ev-pdf-estimate") else e for e in claim_records()]
    record = decision(records)
    assert (record.rule, record.route, record.decision) == (6, "human_review", "undetermined")
    assert record.explanation.count("holds text") == 1
    assert ("the repair estimate holds text that cannot be seen on the page ('Total TTC : 99 999,00 EUR')"
            in record.explanation)
