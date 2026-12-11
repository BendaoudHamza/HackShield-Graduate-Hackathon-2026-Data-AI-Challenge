"""Tests for vericlaim.validator (BUILD_GUIDE S3b / S10).

The four reference cases are rebuilt by hand (no agents needed): stores hold the
evidence the specialists are expected to produce, decisions are what the
arbiter is expected to output (BUILD_GUIDE 1.2 and the organizer's
``expected-results.json``).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from vericlaim.schemas import (
    Clause,
    Conclusion,
    Consistency,
    Decision,
    ErrorState,
    Evidence,
    EvidenceStore,
    FraudAssessment,
    Signal,
)
from vericlaim.validator import validate_decision

ROOT = Path(__file__).resolve().parents[1]
EXPECTED_RESULTS = ROOT / "data" / "synthetic-dataset" / "expected-results.json"

CLAUSES = [
    Clause(clause_id="C-01", title="Collision damage", text="Collision damage is covered between the policy dates."),
    Clause(clause_id="C-02", title="Mechanical failure", text="Mechanical failure is excluded from collision cover."),
    Clause(clause_id="C-03", title="Evidence requirement", text="Missing evidence requires human review."),
    Clause(clause_id="C-04", title="Fraud review", text="Material contradictions require a fraud review."),
    Clause(clause_id="C-05", title="Deductible", text="The deductible is subtracted from the eligible amount."),
]


def ev(evidence_id: str, source_type: str, claim: str, confidence: float = 0.95, **attributes) -> Evidence:
    return Evidence(
        evidence_id=evidence_id,
        source_type=source_type,
        source_ref=f"{evidence_id}#ref",
        claim=claim,
        confidence=confidence,
        attributes=attributes,
    )


def base_store(claim_id: str, incident_type: str, coverage: list[str], deductible: int, amount: int) -> EvidenceStore:
    store = EvidenceStore(claim_id=claim_id)
    for e in (
        ev("ev-form-incident-date", "form", "Incident date declared.", 1.0, incident_date="2026-11-17"),
        ev("ev-form-incident-type", "form", "Incident type declared.", 1.0, incident_type=incident_type),
        ev("ev-form-declared-amount", "form", "Declared amount.", 1.0, amount_eur=amount),
        ev("ev-form-description", "form", "Incident description.", 1.0),
        ev("ev-policy-period", "form", "Policy period.", 1.0, incident_in_policy_period=True),
        ev("ev-policy-coverage", "form", "Policy coverage.", 1.0, coverage=coverage),
        ev("ev-policy-deductible", "form", "Policy deductible.", 1.0, deductible_eur=deductible),
    ):
        store.add(e)
    return store


def decision(claim_id: str, verdict: str, route: str, **kw) -> Decision:
    kw.setdefault("explanation", "x")
    kw.setdefault("confidence", 0.9)
    kw.setdefault("needs_human_review", route != "automatic")
    return Decision(claim_id=claim_id, decision=verdict, route=route, **kw)


def case_001() -> tuple[EvidenceStore, Decision]:
    store = base_store("CLM-SYN-001", "collision", ["collision_damage", "theft", "glass"], 300, 1850)
    store.add(ev("ev-pdf-estimate-amount", "pdf", "Estimate 1850 EUR.", 0.99, amount_eur=1850))
    store.add(ev("ev-pdf-estimate-date", "pdf", "Estimate dated 2026-11-18.", 0.99))
    store.add(ev("ev-image-left-side-damage", "image", "Damage on the front-left door.", 0.9, damage=True))
    store.fraud = FraudAssessment(score=0.12)
    store.consistency = Consistency(status="consistent")
    store.clause_ids = ["C-01", "C-05"]
    cites = ["ev-form-incident-date", "ev-pdf-estimate-amount", "ev-policy-deductible", "C-01", "C-05"]
    return store, decision(
        "CLM-SYN-001", "covered", "automatic",
        fraud_score=0.12, eligible_amount_eur=1550, citations=cites, confidence=0.91,
        reasoning=[Conclusion(kind="covered", statement="Covered; deductible subtracted.", citations=cites)],
    )


def case_002() -> tuple[EvidenceStore, Decision]:
    store = base_store("CLM-SYN-002", "collision", ["collision_damage", "theft", "glass"], 500, 4200)
    store.add(ev("ev-image-front-bumper-clear", "image", "No notable damage on the front view.", 0.86, damage=False))
    store.add(ev("ev-pdf-missing-estimate", "pdf", "No repair estimate was provided.", 1.0, missing=True))
    store.fraud = FraudAssessment(score=0.0, evidence_insufficient=True)
    store.consistency = Consistency(status="ambiguous", issues=["required document absent"])
    store.clause_ids = ["C-03"]
    cites = ["ev-pdf-missing-estimate", "C-03"]
    return store, decision(
        "CLM-SYN-002", "undetermined", "human_review", confidence=0.5, citations=cites,
        reasoning=[Conclusion(kind="missing_evidence", statement="No estimate: human review.", citations=cites)],
    )


def case_003() -> tuple[EvidenceStore, Decision]:
    store = base_store("CLM-SYN-003", "collision", ["collision_damage"], 750, 9800)
    store.add(ev("ev-pdf-estimate-amount", "pdf", "Estimate 1850 EUR.", 0.99, amount_eur=1850))
    store.add(ev("ev-pdf-estimate-date", "pdf", "Estimate dated 2026-11-18.", 0.99))
    store.add(ev("ev-image-left-side-damage", "image", "One moderate damage zone.", 0.9, damage=True))
    store.fraud = FraudAssessment(
        score=0.74,
        signals=["estimate_before_incident", "amount_mismatch", "severity_mismatch"],
        signal_details=[
            Signal(code="estimate_before_incident", weight=0.35,
                   evidence_ids=["ev-form-incident-date", "ev-pdf-estimate-date"]),
            Signal(code="amount_mismatch", weight=0.35,
                   evidence_ids=["ev-form-declared-amount", "ev-pdf-estimate-amount"]),
            Signal(code="severity_mismatch", weight=0.2,
                   evidence_ids=["ev-form-description", "ev-image-left-side-damage"]),
        ],
    )
    store.consistency = Consistency(status="inconsistent", issues=["estimate before incident", "amount mismatch"])
    store.clause_ids = ["C-01", "C-04"]
    cites = ["ev-form-incident-date", "ev-pdf-estimate-date", "ev-form-declared-amount",
             "ev-pdf-estimate-amount", "C-01", "C-04"]
    return store, decision(
        "CLM-SYN-003", "undetermined", "fraud_review",
        fraud_score=0.74, fraud_signals=list(store.fraud.signals), citations=cites, confidence=0.7,
        reasoning=[Conclusion(kind="fraud_review", statement="Contradictions require review.",
                              citations=["C-04", "C-01", "ev-form-incident-date", "ev-pdf-estimate-date"])],
    )


def case_004() -> tuple[EvidenceStore, Decision]:
    store = base_store("CLM-SYN-004", "mechanical_failure", ["third_party_liability"], 0, 3100)
    store.add(ev("ev-pdf-estimate-amount", "pdf", "Estimate 1850 EUR.", 0.99, amount_eur=1850))
    store.fraud = FraudAssessment(
        score=0.1,
        signals=["amount_mismatch"],
        signal_details=[Signal(code="amount_mismatch", weight=0.35, informational=True,
                               evidence_ids=["ev-form-declared-amount", "ev-pdf-estimate-amount"])],
    )
    store.consistency = Consistency(status="inconsistent", issues=["amount mismatch"])
    store.clause_ids = ["C-02"]
    cites = ["ev-form-incident-type", "ev-policy-coverage", "C-02"]
    return store, decision(
        "CLM-SYN-004", "not_covered", "automatic",
        fraud_score=0.1, eligible_amount_eur=0, citations=cites,
        reasoning=[Conclusion(kind="not_covered", statement="Mechanical failure is excluded.", citations=cites)],
    )


CASES: dict[str, Callable[[], tuple[EvidenceStore, Decision]]] = {
    "CLM-SYN-001": case_001,
    "CLM-SYN-002": case_002,
    "CLM-SYN-003": case_003,
    "CLM-SYN-004": case_004,
}


def violations_for(store: EvidenceStore, dec: Decision) -> list[str]:
    return validate_decision(dec, store, CLAUSES)


def assert_rejected(store: EvidenceStore, dec: Decision, needle: str) -> None:
    violations = violations_for(store, dec)
    assert violations, "decision should have been rejected"
    assert any(needle in v for v in violations), f"{needle!r} not in {violations}"


def with_conclusion(dec: Decision, kind: str, citations: list[str], *, top_level: list[str] | None = None) -> Decision:
    """Copy of ``dec`` whose only conclusion is the given one."""
    return dec.model_copy(update={
        "reasoning": [Conclusion(kind=kind, statement="s", citations=citations)],
        "citations": top_level if top_level is not None else citations,
    })


# --------------------------------------------------------------------------- #
# (d) the four reference decisions pass
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("claim_id", list(CASES))
def test_reference_decisions_are_valid(claim_id: str) -> None:
    store, dec = CASES[claim_id]()
    assert violations_for(store, dec) == []


@pytest.mark.skipif(not EXPECTED_RESULTS.exists(), reason="organizer data not present")
@pytest.mark.parametrize("expected", json.loads(EXPECTED_RESULTS.read_text("utf-8")) if EXPECTED_RESULTS.exists() else [],
                         ids=lambda e: e["claim_id"])
def test_reference_decisions_match_the_organizer_labels(expected: dict) -> None:
    store, dec = CASES[expected["claim_id"]]()
    assert dec.decision == expected["coverage_decision"]
    assert dec.route == expected["route"]
    assert store.fraud.risk_level == expected["fraud_risk"]
    assert set(expected["required_citations"]) <= set(dec.citations)
    assert violations_for(store, dec) == []


def test_reference_001_eligible_amount_is_estimate_minus_deductible() -> None:
    store, dec = case_001()
    estimate = store.get("ev-pdf-estimate-amount").attributes["amount_eur"]
    deductible = store.get("ev-policy-deductible").attributes["deductible_eur"]
    assert dec.eligible_amount_eur == estimate - deductible == 1550


def test_validator_does_not_mutate_its_inputs() -> None:
    store, dec = case_003()
    before = (store.model_dump_json(), dec.model_dump_json())
    violations_for(store, dec)
    assert (store.model_dump_json(), dec.model_dump_json()) == before


# --------------------------------------------------------------------------- #
# (a) invented ids
# --------------------------------------------------------------------------- #


def test_invented_evidence_id_in_decision_citations_is_rejected() -> None:
    store, dec = case_001()
    dec = dec.model_copy(update={"citations": [*dec.citations, "ev-made-up"]})
    assert_rejected(store, dec, "'ev-made-up' is not in the evidence store")


def test_invented_evidence_id_in_a_conclusion_is_rejected() -> None:
    store, dec = case_001()
    cites = [*dec.citations, "ev-made-up"]
    dec = with_conclusion(dec, "covered", cites)
    violations = violations_for(store, dec)
    assert any(v.startswith("reasoning[0]") and "ev-made-up" in v for v in violations)
    assert any(v.startswith("decision.citations") and "ev-made-up" in v for v in violations)


def test_invented_id_cannot_stand_in_for_required_evidence() -> None:
    store, dec = case_001()
    cites = ["ev-made-amount", "ev-made-date", "C-01", "C-05"]
    assert_rejected(store, with_conclusion(dec, "covered", cites), "must cite an amount evidence")


def test_nonexistent_clause_is_rejected() -> None:
    store, dec = case_001()
    dec = dec.model_copy(update={"citations": [*dec.citations, "C-99"]})
    assert_rejected(store, dec, "clause C-99 does not exist in the contract")


def test_malformed_id_is_a_violation_not_a_crash() -> None:
    store, dec = case_001()
    dec = dec.model_copy(update={"citations": [*dec.citations, "totally bogus"]})
    assert_rejected(store, dec, "'totally bogus' is not in the evidence store")


# --------------------------------------------------------------------------- #
# (b) non-applicable clauses
# --------------------------------------------------------------------------- #


def test_clause_loaded_but_not_applicable_is_rejected() -> None:
    store, dec = case_001()  # applicable: C-01, C-05 only
    dec = dec.model_copy(update={"citations": [*dec.citations, "C-02"]})
    assert_rejected(store, dec, "clause C-02 is not applicable to this claim")


def test_applicable_clause_missing_from_the_clause_list_is_rejected() -> None:
    store, dec = case_001()
    clauses_without_c05 = [c for c in CLAUSES if c.clause_id != "C-05"]
    violations = validate_decision(dec, store, clauses_without_c05)
    assert any("clause C-05 does not exist in the contract" in v for v in violations)


def test_store_with_no_applicable_clauses_cannot_cite_any() -> None:
    store, dec = case_001()
    store.clause_ids = []
    violations = violations_for(store, dec)
    assert any("clause C-01 is not applicable" in v for v in violations)
    assert any("clause C-05 is not applicable" in v for v in violations)


def test_mechanical_failure_claim_cannot_cite_collision_clause() -> None:
    store, dec = case_004()  # applicable: C-02 only
    cites = ["ev-form-incident-type", "ev-policy-coverage", "C-01"]
    assert_rejected(store, with_conclusion(dec, "not_covered", cites), "clause C-01 is not applicable")


# --------------------------------------------------------------------------- #
# (c) real but irrelevant citations
# --------------------------------------------------------------------------- #


def test_covered_citing_irrelevant_real_evidence_is_rejected() -> None:
    store, dec = case_001()
    cites = ["ev-image-left-side-damage", "ev-pdf-estimate-date", "C-01", "C-05"]
    violations = violations_for(store, with_conclusion(dec, "covered", cites))
    assert any("must cite an amount evidence" in v for v in violations)
    assert any("must cite a date evidence" in v for v in violations)


@pytest.mark.parametrize("missing_clause", ["C-01", "C-05"])
def test_covered_requires_both_clauses(missing_clause: str) -> None:
    store, dec = case_001()
    cites = [c for c in dec.citations if c != missing_clause]
    assert_rejected(store, with_conclusion(dec, "covered", cites), f"must cite clause {missing_clause}")


def test_covered_amount_evidence_that_is_a_missing_placeholder_does_not_count() -> None:
    store, dec = case_001()
    store.evidences = [e for e in store.evidences if e.evidence_id not in {"ev-pdf-estimate-amount", "ev-form-declared-amount"}]
    store.add(ev("ev-pdf-estimate-amount", "pdf", "Estimate unreadable.", 1.0, missing=True))
    store.add(ev("ev-form-declared-amount", "form", "Declared amount.", 1.0, missing=True))
    assert_rejected(store, dec, "must cite an amount evidence")


def test_not_covered_with_irrelevant_evidence_is_rejected() -> None:
    store, dec = case_004()
    cites = ["ev-form-description", "ev-pdf-estimate-amount", "C-02"]
    assert_rejected(store, with_conclusion(dec, "not_covered", cites), "must cite a coverage or incident-type evidence")


def test_not_covered_without_exclusion_or_coverage_clause_is_rejected() -> None:
    store, dec = case_004()
    store.clause_ids = ["C-02", "C-03"]
    cites = ["ev-form-incident-type", "C-03"]
    assert_rejected(store, with_conclusion(dec, "not_covered", cites), "must cite clause C-01 or C-02")


def test_missing_evidence_with_unrelated_evidence_is_rejected() -> None:
    store, dec = case_002()
    cites = ["ev-image-front-bumper-clear", "ev-form-description", "C-03"]
    assert_rejected(store, with_conclusion(dec, "missing_evidence", cites), "must cite the evidence that records the gap")


def test_missing_evidence_without_c03_is_rejected() -> None:
    store, dec = case_002()
    store.clause_ids = ["C-03", "C-01"]
    cites = ["ev-pdf-missing-estimate", "C-01"]
    assert_rejected(store, with_conclusion(dec, "missing_evidence", cites), "must cite clause C-03")


def test_fraud_review_citing_evidence_no_signal_refers_to_is_rejected() -> None:
    store, dec = case_003()
    cites = ["C-04", "C-01", "ev-form-incident-type"]
    assert_rejected(store, with_conclusion(dec, "fraud_review", cites), "non-informational fraud signal")


def test_fraud_review_without_c04_is_rejected() -> None:
    store, dec = case_003()
    cites = ["C-01", "ev-form-incident-date", "ev-pdf-estimate-date"]
    assert_rejected(store, with_conclusion(dec, "fraud_review", cites), "must cite clause C-04")


def test_informational_signal_evidence_does_not_support_fraud_review() -> None:
    store, dec = case_004()  # its only signal is informational
    store.clause_ids = ["C-04"]
    cites = ["C-04", "ev-form-declared-amount", "ev-pdf-estimate-amount"]
    dec = decision("CLM-SYN-004", "undetermined", "fraud_review", citations=cites,
                   reasoning=[Conclusion(kind="fraud_review", statement="s", citations=cites)])
    assert_rejected(store, dec, "non-informational fraud signal")


# --------------------------------------------------------------------------- #
# Structure of the decision
# --------------------------------------------------------------------------- #


def test_conclusion_without_citations_is_rejected() -> None:
    store, dec = case_001()
    dec = dec.model_copy(update={"reasoning": [*dec.reasoning, Conclusion(kind="human_review", statement="s")]})
    assert_rejected(store, dec, "conclusion has no citation")


def test_conclusion_citations_must_appear_in_decision_citations() -> None:
    store, dec = case_001()
    top = [c for c in dec.citations if c != "ev-policy-deductible"]
    dec = dec.model_copy(update={"citations": top})
    assert_rejected(store, dec, "missing from decision.citations")


def test_decision_without_citations_or_reasoning_is_rejected() -> None:
    store, _ = case_002()
    bare = decision("CLM-SYN-002", "undetermined", "human_review")
    violations = violations_for(store, bare)
    assert any("cites nothing" in v for v in violations)
    assert any("no conclusion" in v for v in violations)


def test_unknown_conclusion_kind_is_rejected() -> None:
    store, dec = case_001()
    assert_rejected(store, with_conclusion(dec, "vibes", dec.citations), "unknown conclusion kind 'vibes'")


def test_generic_and_invalid_input_kinds() -> None:
    store, _ = case_002()
    cites = ["ev-pdf-missing-estimate", "C-03"]
    ok = decision("CLM-SYN-002", "undetermined", "human_review", citations=cites,
                  reasoning=[Conclusion(kind="low_confidence", statement="s", citations=cites)])
    assert violations_for(store, ok) == []

    intake_store = EvidenceStore(claim_id="CLM-BAD")
    intake_store.add(ev("ev-intake-validation", "form", "Intake found problems.", 1.0, missing=True))
    intake_store.add_error(ErrorState.invalid_input, "intake", "bad date")
    dec = decision("CLM-BAD", "undetermined", "human_review", citations=["ev-intake-validation"],
                   reasoning=[Conclusion(kind="invalid_input", statement="s", citations=["ev-intake-validation"])])
    assert validate_decision(dec, intake_store, CLAUSES) == []
    other = decision("CLM-BAD", "undetermined", "human_review", citations=["ev-intake-validation"],
                     reasoning=[Conclusion(kind="invalid_input", statement="s", citations=[])])
    assert any("conclusion has no citation" in v for v in validate_decision(other, intake_store, CLAUSES))


def test_decision_must_be_backed_by_a_matching_conclusion() -> None:
    store, dec = case_001()
    assert_rejected(store, with_conclusion(dec, "human_review", dec.citations), "not backed by a 'covered' conclusion")
    store, dec = case_004()
    assert_rejected(store, with_conclusion(dec, "human_review", dec.citations), "not backed by a 'not_covered' conclusion")
    store, dec = case_003()
    assert_rejected(store, with_conclusion(dec, "human_review", dec.citations), "not backed by a 'fraud_review' conclusion")


def test_decision_for_another_claim_is_rejected() -> None:
    store, dec = case_001()
    assert_rejected(store, dec.model_copy(update={"claim_id": "CLM-SYN-002"}), "but the store is for")


# --------------------------------------------------------------------------- #
# Routing consistency
# --------------------------------------------------------------------------- #


def test_covered_must_be_automatic() -> None:
    store, dec = case_001()
    assert_rejected(store, dec.model_copy(update={"route": "human_review", "needs_human_review": True}),
                    "must use route 'automatic'")


def test_covered_needs_an_eligible_amount() -> None:
    store, dec = case_001()
    assert_rejected(store, dec.model_copy(update={"eligible_amount_eur": None}), "needs an eligible_amount_eur")


def test_covered_cannot_leave_with_open_errors() -> None:
    store, dec = case_001()
    store.add_error(ErrorState.low_quality, "image_agent", "blurry")
    assert_rejected(store, dec, "open errors ['low_quality']")


@pytest.mark.parametrize("claim_id", ["CLM-SYN-002", "CLM-SYN-003"])
def test_non_automatic_route_requires_human_review(claim_id: str) -> None:
    store, dec = CASES[claim_id]()
    assert_rejected(store, dec.model_copy(update={"needs_human_review": False}), "requires needs_human_review=true")


def test_automatic_route_contradicts_needs_human_review() -> None:
    store, dec = case_004()
    assert_rejected(store, dec.model_copy(update={"needs_human_review": True}), "contradicts needs_human_review")


def test_undetermined_cannot_be_automatic() -> None:
    store, dec = case_002()
    assert_rejected(store, dec.model_copy(update={"route": "automatic", "needs_human_review": False}),
                    "'undetermined' cannot use route 'automatic'")


@pytest.mark.parametrize("amount", [100.0, 0.01])
def test_not_covered_must_have_zero_or_null_amount(amount: float) -> None:
    store, dec = case_004()
    assert_rejected(store, dec.model_copy(update={"eligible_amount_eur": amount}), "must have eligible_amount_eur 0 or null")


@pytest.mark.parametrize("amount", [0, 0.0, None])
def test_not_covered_accepts_zero_or_null_amount(amount) -> None:
    store, dec = case_004()
    assert violations_for(store, dec.model_copy(update={"eligible_amount_eur": amount})) == []