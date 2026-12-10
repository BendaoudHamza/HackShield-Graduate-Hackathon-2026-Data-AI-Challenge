"""Task 06: blind adjudicator and typed citation-support validator.

Sections:
A. Official dev claims through the real pipeline (expected-results.json).
B. Precedence rules 1-7 on hand-built stores.
C. Typed citation validator: fabricated and real-but-irrelevant ids, typed support.
D. Persistence: decision.json / decision.rejected.json.
E. Blindness: no file I/O imports, attachments removed, file access patched to raise.
"""

import ast
import builtins
import io
import json
import os
import shutil
import socket
from pathlib import Path

import pytest
from pydantic import ValidationError

from vericlaim import adjudicator as adjudicator_module
from vericlaim import citations as citations_module
from vericlaim.adjudicator import (
    AdjudicationRefused,
    ProvisionalStoreError,
    adjudicate,
    check_decision,
    decide,
    fraud_band,
)
from vericlaim.citations import KEY_CONFIDENCE_MIN, validate_citations
from vericlaim.config import DATA_DIR, Settings
from vericlaim.consistency import audit_consistency
from vericlaim.contract import ContractAnalyzer, load_contract
from vericlaim.fraud import replace_assessments, score_fraud
from vericlaim.intake import load_policies
from vericlaim.models.decision import (
    CitationProblemCode,
    CoverageDecision,
    Decision,
    ErrorState,
    ExplanationStatement,
    FraudRisk,
    RejectedDecision,
    ReviewReason,
    StatementKind,
)
from vericlaim.models.evidence import Evidence, EvidenceStore
from vericlaim.pipeline import Orchestrator, save_decision
from vericlaim.pipeline.output import DECISION_FILE, REJECTED_DECISION_FILE
from vericlaim.pipeline.store import assemble_store_dict

CLAIMS_FILE = DATA_DIR / "synthetic-dataset" / "claims.json"
EXPECTED_FILE = DATA_DIR / "synthetic-dataset" / "expected-results.json"
SAMPLE_DIR = DATA_DIR / "sample-claim"
EXPECTED = {row["claim_id"]: row for row in json.loads(EXPECTED_FILE.read_text(encoding="utf-8"))}
SETTINGS = Settings(llm_api_key=None, llm_model=None, runs_dir=Path("unused"), embedding_model=None)
ACCUSATIONS = ("fraudulent", "is fraud", "committed fraud", "guilty", "proof of fraud.")

SOURCES = {"form": "form", "policy": "contract", "pdf": "pdf", "image": "image", "contract": "contract"}


# --- helpers --------------------------------------------------------------------------------------

def fact(evidence_id, *, confidence=1.0, source=None, **attributes):
    source = source or SOURCES[evidence_id.split("-")[1]]
    return Evidence(evidence_id=evidence_id, source_type=source, source_ref="test#1",
                    claim=f"Test fact {evidence_id}", confidence=confidence, attributes=attributes or None)


def clean_facts():
    """A clean, covered collision claim (same facts as CLM-SYN-001)."""
    facts = [
        fact("ev-form-incident-date", incident_date="2026-11-17"),
        fact("ev-form-incident-type", incident_type="collision"),
        fact("ev-form-description", description="Lateral impact while parking."),
        fact("ev-form-declared-amount", amount_eur=1850.0),
        fact("ev-form-reported-by", reported_by="policyholder"),
        fact("ev-policy-reference", policy_id="POL-T-1"),
        fact("ev-policy-effective-from", effective_from="2026-01-01"),
        fact("ev-policy-effective-to", effective_to="2026-12-31"),
        fact("ev-policy-coverage", coverage=["collision_damage", "glass"]),
        fact("ev-policy-deductible", deductible_eur=300.0),
        fact("ev-pdf-document", confidence=0.99, document_type="repair_estimate"),
        fact("ev-pdf-estimate-amount", confidence=0.99, amount_eur=1850.0),
        fact("ev-pdf-estimate-date", confidence=0.99, estimate_date="2026-11-18"),
    ]
    return {e.evidence_id: e for e in facts}


def with_facts(*changes, remove=(), **attribute_changes):
    """Clean facts with evidences replaced/added (``changes``) or removed (``remove``)."""
    facts = clean_facts()
    for evidence_id in remove:
        facts.pop(evidence_id)
    for evidence in changes:
        facts[evidence.evidence_id] = evidence
    return list(facts.values())


def assessed(evidences, claim_id="CLM-T-001"):
    """A complete store: the real consistency auditor and fraud aggregator have run."""
    store = EvidenceStore.model_validate(assemble_store_dict(claim_id, evidences))
    consistency = audit_consistency(store)
    return replace_assessments(store, consistency, score_fraud(store, consistency))


def raw_store(evidences, *, score=0.0, signals=(), status="consistent", issues=(), claim_id="CLM-T-001"):
    """A store with hand-written fraud and consistency blocks."""
    raw = assemble_store_dict(claim_id, evidences)
    raw["fraud"] = {"score": score, "signals": list(signals)}
    raw["consistency"] = {"status": status, "issues": list(issues)}
    return EvidenceStore.model_validate(raw)


def kinds(decision):
    return [s.kind for s in decision.reasoning]


def statement(decision, kind):
    return next(s for s in decision.reasoning if s.kind == kind)


def assert_valid(decision, store):
    report = validate_citations(decision, store)
    assert report.valid, report.problems


def no_accusation(decision):
    text = decision.explanation.lower()
    return all(term not in text for term in ACCUSATIONS)


# --- A. official dev claims -----------------------------------------------------------------------

@pytest.fixture(scope="module")
def dev_stores():
    orchestrator = Orchestrator(policies=load_policies(), settings=SETTINGS, contract_analyzer=ContractAnalyzer())
    stores = {}
    for result in orchestrator.process_file(CLAIMS_FILE):
        store = result.evidence_store
        consistency = audit_consistency(store)
        stores[result.claim_id] = (replace_assessments(store, consistency, score_fraud(store, consistency)),
                                   result.error_states)
    return stores


@pytest.mark.parametrize("claim_id", sorted(EXPECTED))
def test_dev_claims_match_expected_results(dev_stores, claim_id):
    store, states = dev_stores[claim_id]
    outcome = decide(store, error_states=states)
    expected = EXPECTED[claim_id]
    assert outcome.accepted, outcome.report.problems
    decision = outcome.decision
    assert decision.decision == expected["coverage_decision"]
    assert decision.route == expected["route"]
    assert decision.fraud_risk == expected["fraud_risk"]
    assert set(expected["required_citations"]) <= set(decision.citations)
    assert decision.explanation == " ".join(s.statement for s in decision.reasoning)
    assert no_accusation(decision)


def test_dev_claim_001_amount_and_citations(dev_stores):
    decision = decide(dev_stores["CLM-SYN-001"][0]).decision
    assert decision.eligible_amount_eur == 1550.0  # 1850 estimate - 300 deductible
    assert {"ev-form-incident-date", "ev-pdf-estimate-amount", "ev-policy-deductible", "C-01", "C-05"} <= set(
        decision.citations)
    assert kinds(decision) == [StatementKind.COVERAGE, StatementKind.AMOUNT]
    assert decision.confidence == 0.99 and not decision.needs_human_review and decision.error_states == []


def test_dev_claim_002_missing_estimate_stays_above_fraud(dev_stores):
    decision = decide(dev_stores["CLM-SYN-002"][0]).decision
    assert decision.review_reason == ReviewReason.MISSING_EVIDENCE
    assert statement(decision, StatementKind.EVIDENCE_GAP).cites == ["C-03", "ev-form-missing-repair-estimate"]
    assert decision.eligible_amount_eur is None and ErrorState.NEEDS_HUMAN_REVIEW in decision.error_states


def test_dev_claim_003_fraud_review_cites_both_dates_and_c04(dev_stores):
    store = dev_stores["CLM-SYN-003"][0]
    decision = decide(store).decision
    assert decision.fraud_score == 0.65 and decision.review_reason == ReviewReason.FRAUD_SIGNALS
    assert decision.fraud_signals == store.fraud.signals
    chronology = statement(decision, StatementKind.CHRONOLOGY)
    assert chronology.cites == ["C-04", "ev-form-incident-date", "ev-pdf-estimate-date"]
    assert statement(decision, StatementKind.DISCREPANCY).cites == ["C-04", "ev-form-declared-amount",
                                                                     "ev-pdf-estimate-amount"]
    assert "not proof of fraud" in decision.explanation


def test_dev_claim_004_exclusion_short_circuits_estimate_anomalies(dev_stores):
    store = dev_stores["CLM-SYN-004"][0]
    assert store.consistency.status == "inconsistent"  # anomalies stay in the store's trace
    decision = decide(store).decision
    assert kinds(decision) == [StatementKind.EXCLUSION]
    assert decision.citations == ["C-02", "ev-form-incident-type"]


def test_dev_decisions_do_not_depend_on_claim_id(dev_stores):
    for claim_id, (store, _) in dev_stores.items():
        renamed = EvidenceStore.model_validate({**store.model_dump(), "claim_id": "CLM-OTHER-999"})
        original = decide(store).decision.model_dump(exclude={"claim_id"})
        assert decide(renamed).decision.model_dump(exclude={"claim_id"}) == original


# --- B. precedence --------------------------------------------------------------------------------

def test_rule1_provisional_store_is_refused():
    store = EvidenceStore.model_validate(assemble_store_dict("CLM-T-001", with_facts()))
    with pytest.raises(ProvisionalStoreError, match="provisional"):
        adjudicate(store)
    with pytest.raises(ProvisionalStoreError):
        decide(store)


def test_rule1_half_provisional_store_is_refused():
    raw = assemble_store_dict("CLM-T-001", with_facts())
    raw["consistency"] = {"status": "consistent", "issues": []}  # fraud still a placeholder
    with pytest.raises(ProvisionalStoreError):
        adjudicate(EvidenceStore.model_validate(raw))


@pytest.mark.parametrize("state", [ErrorState.INVALID_INPUT, "invalid_input"])
def test_rule1_invalid_input_is_refused(state):
    with pytest.raises(AdjudicationRefused) as raised:
        adjudicate(assessed(with_facts()), error_states=[state])
    assert raised.value.error_state == ErrorState.INVALID_INPUT


def test_rule2_exclusion_beats_a_high_fraud_score():
    evidences = with_facts(fact("ev-form-incident-type", incident_type="mechanical_failure"))
    signal = "amount_mismatch (+0.3): Amount signal. [ev-form-declared-amount, ev-pdf-estimate-amount]"
    store = raw_store(evidences, score=0.95, status="inconsistent", signals=[signal],
                      issues=["[material] Amounts differ. [ev-form-declared-amount, ev-pdf-estimate-amount]"])
    decision = decide(store).decision
    assert (decision.decision, decision.route, decision.fraud_risk) == ("not_covered", "automatic", "low")
    assert decision.citations == ["C-02", "ev-form-incident-type"] and decision.eligible_amount_eur is None


def test_rule3_outside_policy_period_beats_fraud_and_evidence_gap():
    store = assessed(with_facts(
        fact("ev-policy-effective-from", effective_from="2025-01-01"),
        fact("ev-policy-effective-to", effective_to="2025-12-31"),
        fact("ev-pdf-estimate-date", confidence=0.99, estimate_date="2026-11-10"),  # backdated as well
    ))
    outcome = decide(store)
    decision = outcome.decision
    assert outcome.accepted, outcome.report.problems
    assert (decision.decision, decision.route, decision.fraud_risk) == ("not_covered", "automatic", "medium")
    # The refusal rests on C-01; the backdated estimate behind the medium band is explained, not hidden.
    assert kinds(decision) == [StatementKind.COVERAGE, StatementKind.CHRONOLOGY, StatementKind.FRAUD_RISK]
    assert statement(decision, StatementKind.COVERAGE).cites == [
        "C-01", "ev-form-incident-date", "ev-policy-effective-from", "ev-policy-effective-to"]
    assert statement(decision, StatementKind.CHRONOLOGY).cites == [
        "C-04", "ev-form-incident-date", "ev-pdf-estimate-date"]
    assert "outside the policy period" in decision.explanation
    assert "do not change the contract refusal" in decision.explanation
    assert "an investigator reviews" not in decision.explanation
    assert no_accusation(decision)


def test_rule3_missing_guarantee_explains_a_material_conflict_and_fraud_band():
    store = assessed(with_facts(fact("ev-policy-coverage", coverage=["third_party_liability"]),
                                fact("ev-form-declared-amount", amount_eur=4000.0)))
    outcome = decide(store)
    decision = outcome.decision
    assert outcome.accepted, outcome.report.problems
    assert (decision.decision, decision.route, decision.fraud_risk) == ("not_covered", "automatic", "medium")
    assert kinds(decision) == [StatementKind.GUARANTEE, StatementKind.DISCREPANCY, StatementKind.FRAUD_RISK]
    assert statement(decision, StatementKind.DISCREPANCY).cites == [
        "C-04", "ev-form-declared-amount", "ev-pdf-estimate-amount"]
    assert decision.eligible_amount_eur is None and no_accusation(decision)


def test_rule3_low_band_without_material_issue_cites_only_c01():
    store = assessed(with_facts(fact("ev-policy-coverage", coverage=["third_party_liability"]),
                                fact("ev-form-declared-amount", amount_eur=2200.0)))  # minor mismatch only
    decision = decide(store).decision
    assert decision.fraud_risk == "low" and kinds(decision) == [StatementKind.GUARANTEE]
    assert "C-04" not in decision.citations


def test_declaration_before_incident_goes_to_fraud_review():
    store = assessed(with_facts(fact("ev-form-declared-at", declared_at="2026-11-16T09:30:00+01:00")))
    outcome = decide(store)
    decision = outcome.decision
    assert outcome.accepted, outcome.report.problems
    assert (decision.decision, decision.route) == ("undetermined", "fraud_review")
    assert decision.review_reason == ReviewReason.CONTRADICTION
    discrepancy = statement(decision, StatementKind.DISCREPANCY)
    assert discrepancy.cites == ["C-04", "ev-form-incident-date", "ev-form-declared-at"]
    assert "Declaration date 2026-11-16 precedes incident date 2026-11-17" in discrepancy.statement
    assert no_accusation(decision)


def test_rule3_policy_without_the_required_guarantee():
    store = assessed(with_facts(fact("ev-policy-coverage", coverage=["third_party_liability"])))
    decision = decide(store).decision
    assert (decision.decision, decision.route) == ("not_covered", "automatic")
    assert kinds(decision) == [StatementKind.GUARANTEE]
    assert decision.citations == ["C-01", "ev-form-incident-type", "ev-policy-coverage"]


def test_rule3_inclusive_policy_bounds_are_covered():
    store = assessed(with_facts(fact("ev-form-incident-date", incident_date="2026-12-31"),
                                fact("ev-pdf-estimate-date", estimate_date="2026-12-31")))
    assert decide(store).decision.decision == "covered"


def test_rule4_missing_photo_stays_above_a_backdated_estimate():
    store = assessed(with_facts(
        fact("ev-form-missing-damage-photo", status="missing", missing="damage_photo"),
        fact("ev-pdf-estimate-date", confidence=0.99, estimate_date="2026-11-10"),
    ))
    assert store.fraud.score == 0.35  # the signal is scored, but the evidence gap decides the route
    decision = decide(store).decision
    assert (decision.decision, decision.route, decision.fraud_risk) == ("undetermined", "human_review", "unknown")
    assert decision.review_reason == ReviewReason.MISSING_EVIDENCE
    assert kinds(decision) == [StatementKind.EVIDENCE_GAP]
    assert "C-03" in decision.citations and "C-04" not in decision.citations


def test_rule4_unreadable_estimate():
    store = assessed(with_facts(
        fact("ev-pdf-document", confidence=0.0, status="extraction_failed", document_type="repair_estimate"),
        remove=("ev-pdf-estimate-amount", "ev-pdf-estimate-date"),
    ))
    decision = decide(store, error_states=[ErrorState.EXTRACTION_FAILED]).decision
    assert (decision.route, decision.fraud_risk) == ("human_review", "unknown")
    assert statement(decision, StatementKind.EVIDENCE_GAP).cites == ["C-03", "ev-pdf-document"]
    assert decision.error_states == [ErrorState.EXTRACTION_FAILED, ErrorState.NEEDS_HUMAN_REVIEW]


def test_rule5_backdated_estimate_alone_goes_to_fraud_review_at_medium_score():
    store = assessed(with_facts(fact("ev-pdf-estimate-date", confidence=0.99, estimate_date="2026-11-16")))
    decision = decide(store).decision
    assert store.fraud.score == 0.35 and fraud_band(store.fraud.score) == FraudRisk.MEDIUM
    assert (decision.decision, decision.route, decision.fraud_risk) == ("undetermined", "fraud_review", "medium")
    assert decision.review_reason == ReviewReason.CONTRADICTION
    assert {"C-01", "C-04", "ev-form-incident-date", "ev-pdf-estimate-date"} <= set(decision.citations)
    assert kinds(decision) == [StatementKind.COVERAGE, StatementKind.CHRONOLOGY, StatementKind.FRAUD_RISK]
    assert no_accusation(decision)


def test_rule5_material_amount_mismatch():
    store = assessed(with_facts(fact("ev-form-declared-amount", amount_eur=4000.0)))
    decision = decide(store).decision
    assert decision.route == "fraud_review"
    assert statement(decision, StatementKind.DISCREPANCY).cites == ["C-04", "ev-form-declared-amount",
                                                                     "ev-pdf-estimate-amount"]


def test_rule5_high_score_without_a_material_issue():
    store = raw_store(with_facts(), score=0.6,
                      signals=["late_declaration (+0.6): Declaration timing signal. "
                               "[ev-form-incident-date, ev-form-declared-amount]"])
    decision = decide(store).decision
    assert (decision.route, decision.fraud_risk, decision.review_reason) == ("fraud_review", "high", "fraud_signals")
    assert kinds(decision) == [StatementKind.COVERAGE, StatementKind.FRAUD_RISK]


def test_rule6_medium_score_without_a_material_issue():
    store = raw_store(with_facts(), score=0.3,
                      signals=["recent_policy (+0.3): Policy timing signal. "
                               "[ev-form-incident-date, ev-policy-effective-from]"])
    decision = decide(store).decision
    assert (decision.decision, decision.route, decision.fraud_risk) == ("undetermined", "human_review", "medium")
    assert decision.review_reason == ReviewReason.FRAUD_SIGNALS
    assert statement(decision, StatementKind.FRAUD_RISK).cites == [
        "C-04", "ev-form-incident-date", "ev-policy-effective-from"]


def test_rule6_minor_inconsistency_is_ambiguous():
    store = assessed(with_facts(fact("ev-form-declared-amount", amount_eur=2200.0)))  # ratio 1.19: minor
    assert store.consistency.status == "ambiguous" and store.fraud.score == 0
    decision = decide(store).decision
    assert (decision.route, decision.fraud_risk, decision.review_reason) == ("human_review", "low", "contradiction")
    assert statement(decision, StatementKind.AMBIGUITY).cites == ["ev-form-declared-amount", "ev-pdf-estimate-amount"]


@pytest.mark.parametrize("confidence, status, route", [
    (0.65, "low_quality", "human_review"),  # low-confidence OCR
    (0.69, None, "human_review"),
    (KEY_CONFIDENCE_MIN, None, "automatic"),
])
def test_rule6_key_evidence_confidence_threshold(confidence, status, route):
    attributes = {"amount_eur": 1850.0, **({"status": status} if status else {})}
    store = assessed(with_facts(fact("ev-pdf-estimate-amount", confidence=confidence, **attributes)))
    decision = decide(store).decision
    assert decision.route == route
    if route == "human_review":
        assert decision.review_reason == ReviewReason.LOW_CONFIDENCE
        assert statement(decision, StatementKind.LOW_CONFIDENCE).cites == ["ev-pdf-estimate-amount"]
    else:
        assert decision.confidence == KEY_CONFIDENCE_MIN


def test_rule6_policy_not_in_registry():
    store = assessed([
        *with_facts(remove=("ev-policy-reference", "ev-policy-effective-from", "ev-policy-effective-to",
                            "ev-policy-coverage", "ev-policy-deductible")),
        fact("ev-policy-reference", source="form", policy_id="POL-UNKNOWN"),
        fact("ev-policy-missing-effective-period", source="form", status="missing", missing="policy_effective_period"),
    ])
    decision = decide(store).decision
    assert (decision.route, decision.review_reason) == ("human_review", "missing_evidence")
    assert statement(decision, StatementKind.UNVERIFIED).cites == ["ev-policy-reference",
                                                                    "ev-policy-missing-effective-period"]


def test_rule6_incident_type_without_a_clause():
    store = assessed(with_facts(fact("ev-form-incident-type", incident_type="theft")))
    decision = decide(store).decision
    assert (decision.decision, decision.route) == ("undetermined", "human_review")
    assert "No contract clause decides automatically on a 'theft' claim." in decision.explanation


def test_incident_type_named_like_a_guarantee_does_not_crash():
    store = assessed(with_facts(fact("ev-form-incident-type", incident_type="collision_damage"),
                                fact("ev-policy-coverage", coverage=["glass"])))
    outcome = decide(store)
    assert outcome.accepted, outcome.report.problems
    assert outcome.decision.decision == "not_covered" and kinds(outcome.decision) == [StatementKind.GUARANTEE]


def test_rule5_states_coverage_only_when_it_is_established():
    store = assessed(with_facts(fact("ev-policy-coverage", coverage="collision_damage, glass"),  # not a list
                                fact("ev-pdf-estimate-date", confidence=0.99, estimate_date="2026-11-16")))
    outcome = decide(store)
    assert outcome.accepted, outcome.report.problems
    assert outcome.decision.route == "fraud_review"
    assert StatementKind.COVERAGE not in kinds(outcome.decision)
    assert "lists the" not in outcome.decision.explanation


def test_rule6_conflicting_estimate_versions_never_pay_automatically():
    store = raw_store(with_facts(fact("ev-pdf-estimate-amount-v2", confidence=0.99, amount_eur=1900.0)))
    decision = decide(store).decision  # blocks say "consistent", but two amounts are recorded
    assert decision.route == "human_review" and decision.eligible_amount_eur is None
    assert statement(decision, StatementKind.UNVERIFIED).cites == ["ev-pdf-estimate-amount",
                                                                    "ev-pdf-estimate-amount-v2"]


@pytest.mark.parametrize("estimate, deductible, eligible", [(1850.0, 300.0, 1550.0), (200.0, 300.0, 0.0),
                                                            (1275.5, 200.0, 1075.5), (900.0, 0.0, 900.0)])
def test_rule7_eligible_amount(estimate, deductible, eligible):
    store = assessed(with_facts(fact("ev-pdf-estimate-amount", amount_eur=estimate),
                                fact("ev-form-declared-amount", amount_eur=estimate),
                                fact("ev-policy-deductible", deductible_eur=deductible)))
    outcome = decide(store)
    assert outcome.accepted, outcome.report.problems
    assert outcome.decision.eligible_amount_eur == eligible
    assert outcome.decision.outcome == "covered" and outcome.decision.fraud_risk == "low"


@pytest.mark.parametrize("bad_block", [
    {"issues": ["something odd happened"], "status": "ambiguous"},
    {"issues": [], "status": "inconsistent"},
    {"issues": ["[minor] Small thing. [ev-form-declared-amount]"], "status": "inconsistent"},
])
def test_unreadable_consistency_block_is_refused(bad_block):
    with pytest.raises(AdjudicationRefused):
        adjudicate(raw_store(with_facts(), **bad_block))


def test_unreadable_fraud_block_is_refused():
    with pytest.raises(AdjudicationRefused, match="fraud signal"):
        adjudicate(raw_store(with_facts(), score=0.4, signals=["high risk!"]))
    with pytest.raises(AdjudicationRefused, match="names no signal"):
        adjudicate(raw_store(with_facts(), score=0.4))


@pytest.mark.parametrize("score, band", [(0.0, "low"), (0.2999, "low"), (0.30, "medium"), (0.5999, "medium"),
                                         (0.60, "high"), (1.0, "high")])
def test_fraud_bands(score, band):
    assert fraud_band(score) == band


# --- C. typed citation validator ------------------------------------------------------------------

@pytest.fixture
def covered():
    store = assessed(with_facts())
    decision = decide(store).decision
    assert decision.decision == "covered"
    return store, decision


def replace_statement(decision, kind, cites=None, text=None):
    reasoning = [ExplanationStatement(statement=text or s.statement, kind=s.kind, cites=cites or s.cites)
                 if s.kind == kind else s for s in decision.reasoning]
    citations = list(dict.fromkeys(c for s in reasoning for c in s.cites))
    return decision.model_copy(update={"reasoning": reasoning, "citations": citations})


def test_fabricated_id_in_citations_is_rejected_and_persisted(covered, tmp_path):
    store, decision = covered
    tampered = decision.model_copy(update={"citations": [*decision.citations, "ev-fake-999"]})
    outcome = check_decision(tampered, store)
    assert not outcome.accepted and outcome.decision is None
    assert outcome.rejected.error_state == ErrorState.CITATION_INVALID
    assert {(p.code, p.citation) for p in outcome.rejected.problems} == {
        (CitationProblemCode.UNKNOWN_EVIDENCE, "ev-fake-999")}

    path = save_decision(outcome.record(), tmp_path)
    assert path.name == REJECTED_DECISION_FILE and not (tmp_path / DECISION_FILE).exists()
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["error_state"] == "citation_invalid"
    assert saved["problems"][0]["citation"] == "ev-fake-999"
    assert "ev-fake-999" in saved["decision"]["citations"]
    assert RejectedDecision.model_validate(saved).claim_id == "CLM-T-001"


def test_real_but_irrelevant_id_in_citations_is_rejected(covered, tmp_path):
    store, decision = covered
    assert store.get("ev-form-reported-by") is not None  # real...
    tampered = decision.model_copy(update={"citations": [*decision.citations, "ev-form-reported-by"]})
    outcome = check_decision(tampered, store)
    assert not outcome.accepted
    assert outcome.report.codes() == {CitationProblemCode.NOT_EXPLAINED}  # ...but supports nothing
    path = save_decision(outcome.record(), tmp_path)
    assert json.loads(path.read_text(encoding="utf-8"))["error_state"] == "citation_invalid"


def test_real_but_irrelevant_id_inside_a_statement_is_rejected(covered):
    store, decision = covered
    amount = statement(decision, StatementKind.AMOUNT)
    tampered = replace_statement(decision, StatementKind.AMOUNT, [*amount.cites, "ev-form-reported-by"])
    report = validate_citations(tampered, store)
    assert [(p.code, p.citation) for p in report.problems] == [(CitationProblemCode.IRRELEVANT, "ev-form-reported-by")]


def test_fabricated_id_inside_a_statement_is_rejected(covered):
    store, decision = covered
    tampered = replace_statement(decision, StatementKind.COVERAGE,
                                 [*statement(decision, StatementKind.COVERAGE).cites, "ev-fake-999"])
    report = validate_citations(tampered, store)
    assert (CitationProblemCode.UNKNOWN_EVIDENCE, "ev-fake-999") in {(p.code, p.citation) for p in report.problems}


def test_unknown_clause_is_rejected(covered):
    store, decision = covered
    tampered = decision.model_copy(update={"citations": [*decision.citations, "C-99"]})
    assert validate_citations(tampered, store).codes() == {CitationProblemCode.UNKNOWN_CLAUSE}


def test_irrelevant_clause_on_a_statement_is_rejected(covered):
    store, decision = covered
    tampered = replace_statement(decision, StatementKind.AMOUNT,
                                 [*statement(decision, StatementKind.AMOUNT).cites, "C-02"])
    report = validate_citations(tampered, store)
    assert [(p.code, p.citation) for p in report.problems] == [(CitationProblemCode.IRRELEVANT, "C-02")]


@pytest.mark.parametrize("kind, dropped, label", [
    (StatementKind.AMOUNT, "ev-policy-deductible", "ev-policy-deductible"),
    (StatementKind.AMOUNT, "ev-pdf-estimate-amount", "ev-pdf-estimate-amount"),
    (StatementKind.AMOUNT, "C-05", "C-05"),
    (StatementKind.COVERAGE, "ev-policy-effective-to", "ev-policy-effective-to"),
    (StatementKind.COVERAGE, "C-01", "C-01"),
])
def test_typed_support_requires_each_citation(covered, kind, dropped, label):
    store, decision = covered
    cites = [c for c in statement(decision, kind).cites if c != dropped]
    report = validate_citations(replace_statement(decision, kind, cites), store)
    assert (CitationProblemCode.MISSING_SUPPORT, label) in {(p.code, p.citation) for p in report.problems}


def test_chronology_requires_both_dates_and_c04():
    store = assessed(with_facts(fact("ev-pdf-estimate-date", confidence=0.99, estimate_date="2026-11-16")))
    decision = decide(store).decision
    assert_valid(decision, store)
    for dropped in ("C-04", "ev-form-incident-date", "ev-pdf-estimate-date"):
        cites = [c for c in statement(decision, StatementKind.CHRONOLOGY).cites if c != dropped]
        report = validate_citations(replace_statement(decision, StatementKind.CHRONOLOGY, cites), store)
        assert CitationProblemCode.MISSING_SUPPORT in report.codes(), dropped


def test_exclusion_requires_incident_type_and_c02(dev_stores):
    store = dev_stores["CLM-SYN-004"][0]
    decision = decide(store).decision
    for cites, missing in ((["C-02"], "ev-form-incident-type"), (["ev-form-incident-type"], "C-02")):
        report = validate_citations(replace_statement(decision, StatementKind.EXCLUSION, cites), store)
        assert (CitationProblemCode.MISSING_SUPPORT, missing) in {(p.code, p.citation) for p in report.problems}


def test_exclusion_on_a_collision_is_contradicted(covered):
    store, decision = covered
    tampered = decision.model_copy(update={
        "decision": CoverageDecision.NOT_COVERED, "outcome": "not_covered", "eligible_amount_eur": None,
        "reasoning": [ExplanationStatement(statement="Excluded (C-02).", kind=StatementKind.EXCLUSION,
                                           cites=["C-02", "ev-form-incident-type"])],
        "citations": ["C-02", "ev-form-incident-type"]})
    assert validate_citations(tampered, store).codes() == {CitationProblemCode.CONTRADICTED}


def test_wrong_eligible_amount_is_contradicted(covered):
    store, decision = covered
    tampered = decision.model_copy(update={"eligible_amount_eur": 1850.0})  # deductible not applied
    assert validate_citations(tampered, store).codes() == {CitationProblemCode.CONTRADICTED}


def test_chronology_claim_on_a_correctly_dated_estimate_is_contradicted(covered):
    store, decision = covered
    fake = ExplanationStatement(statement="The estimate predates the incident (C-04).",
                                kind=StatementKind.CHRONOLOGY,
                                cites=["C-04", "ev-form-incident-date", "ev-pdf-estimate-date"])
    tampered = decision.model_copy(update={"reasoning": [*decision.reasoning, fake],
                                           "citations": [*decision.citations, "C-04", "ev-pdf-estimate-date"]})
    assert validate_citations(tampered, store).codes() == {CitationProblemCode.CONTRADICTED}


def test_covered_decision_outside_the_period_is_contradicted():
    store = assessed(with_facts(fact("ev-policy-effective-to", effective_to="2026-06-30")))
    real = decide(store).decision
    assert real.decision == "not_covered"
    covered_store = assessed(with_facts())
    forged = decide(covered_store).decision.model_copy(update={"claim_id": store.claim_id})
    assert CitationProblemCode.CONTRADICTED in validate_citations(forged, store).codes()


def test_conflict_statement_must_cite_one_recorded_conflict():
    store = assessed(with_facts(fact("ev-form-declared-amount", amount_eur=4000.0)))
    decision = decide(store).decision
    tampered = replace_statement(decision, StatementKind.DISCREPANCY,
                                 ["C-04", "ev-form-declared-amount", "ev-policy-deductible"])
    codes = validate_citations(tampered, store).codes()
    assert CitationProblemCode.IRRELEVANT in codes


def test_statement_citation_missing_from_decision_citations(covered):
    store, decision = covered
    tampered = decision.model_copy(update={"citations": [c for c in decision.citations if c != "C-05"]})
    assert validate_citations(tampered, store).codes() == {CitationProblemCode.NOT_LISTED}


@pytest.mark.parametrize("reasoning_kinds, code", [
    ([], CitationProblemCode.INCOMPLETE_DECISION),
    ([StatementKind.COVERAGE], CitationProblemCode.INCOMPLETE_DECISION),  # covered without an amount statement
])
def test_incomplete_decisions_are_rejected(covered, reasoning_kinds, code):
    store, decision = covered
    reasoning = [s for s in decision.reasoning if s.kind in reasoning_kinds]
    citations = list(dict.fromkeys(c for s in reasoning for c in s.cites)) or ["C-01"]
    tampered = decision.model_copy(update={"reasoning": reasoning, "citations": citations})
    assert code in validate_citations(tampered, store).codes()


def test_decision_checked_against_another_claims_store(covered, dev_stores):
    _, decision = covered
    other = dev_stores["CLM-SYN-001"][0]
    assert CitationProblemCode.CONTRADICTED in validate_citations(decision, other).codes()


def test_contract_clause_list_can_be_supplied(covered):
    store, decision = covered
    index = load_contract()
    assert check_decision(decision, store, index.ids).accepted
    outcome = check_decision(decision, store, ["C-01"])  # a contract without C-05
    assert not outcome.accepted
    assert (CitationProblemCode.UNKNOWN_CLAUSE, "C-05") in {(p.code, p.citation) for p in outcome.rejected.problems}


def test_every_adjudicated_decision_passes_its_own_validator(dev_stores):
    for store, states in dev_stores.values():
        assert decide(store, error_states=states).accepted


def test_explanation_statement_model():
    with pytest.raises(ValidationError):
        ExplanationStatement(statement="x", kind="amount", cites=[])
    with pytest.raises(ValidationError):
        ExplanationStatement(statement="x", kind="opinion", cites=["C-01"])
    with pytest.raises(ValidationError):
        ExplanationStatement(statement="x", kind="amount", cites=["not-an-id"])
    with pytest.raises(ValidationError):
        RejectedDecision(claim_id="CLM-T-001", problems=[], decision={})


# --- D. persistence -------------------------------------------------------------------------------

def test_accepted_decision_replaces_a_stale_rejection(covered, tmp_path):
    store, decision = covered
    (tmp_path / REJECTED_DECISION_FILE).write_text("{}", encoding="utf-8")
    path = save_decision(decide(store).record(), tmp_path)
    assert path.name == DECISION_FILE and not (tmp_path / REJECTED_DECISION_FILE).exists()
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert Decision.model_validate(saved) == decision
    assert "review_reason" not in saved  # None fields are omitted


def test_rejection_replaces_a_stale_decision(covered, tmp_path):
    store, decision = covered
    save_decision(decision, tmp_path)
    tampered = decision.model_copy(update={"citations": [*decision.citations, "ev-fake-999"]})
    save_decision(check_decision(tampered, store).record(), tmp_path)
    assert not (tmp_path / DECISION_FILE).exists() and (tmp_path / REJECTED_DECISION_FILE).exists()


# --- E. blindness ---------------------------------------------------------------------------------

IO_MODULES = {"os", "io", "pathlib", "shutil", "tempfile", "glob", "json", "pickle", "csv", "socket", "urllib",
              "http", "requests", "httpx", "subprocess", "sqlite3", "builtins", "fitz", "pytesseract", "litellm"}


@pytest.mark.parametrize("module", [adjudicator_module, citations_module])
def test_decision_modules_import_no_file_or_network_library(module):
    tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            assert node.func.id not in {"open", "exec", "eval", "__import__"}
    assert not imported & IO_MODULES


def _blind_claim(tmp_path):
    attachments = tmp_path / "attachments"
    attachments.mkdir()
    shutil.copy(SAMPLE_DIR / "damage-left-side.svg", attachments / "photo.svg")
    shutil.copy(SAMPLE_DIR / "repair-estimate.txt", attachments / "estimate.txt")
    claim = {"claim_id": "CLM-BLIND-001", "policy_id": "POL-SYN-AUTO-001",
             "incident": {"date": "2026-11-17", "type": "collision", "description": "Lateral impact while parking."},
             "estimated_amount_eur": 1850, "attachments": ["attachments/photo.svg", "attachments/estimate.txt"]}
    orchestrator = Orchestrator(policies=load_policies(), settings=SETTINGS, allowed_root=tmp_path,
                                contract_analyzer=ContractAnalyzer())
    result = orchestrator.process_claim(claim, base_dir=tmp_path)
    store = result.evidence_store
    consistency = audit_consistency(store)
    return attachments, replace_assessments(store, consistency, score_fraud(store, consistency))


@pytest.fixture
def no_io(monkeypatch):
    """Make every file and network access raise while the fixture is active."""
    calls = []

    def reject(*args, **kwargs):
        calls.append(args[:1])
        raise AssertionError(f"file or network access during adjudication: {args[:1]}")

    def patch():
        for target, name in [(builtins, "open"), (io, "open"), (io, "open_code"), (os, "open"), (os, "listdir"),
                             (os, "scandir"), (os, "stat"), (Path, "open"), (Path, "read_text"), (Path, "read_bytes"),
                             (Path, "exists"), (Path, "iterdir"), (socket, "socket"), (socket, "create_connection")]:
            monkeypatch.setattr(target, name, reject)
        return calls

    return patch


def test_blind_with_attachments_removed(tmp_path):
    attachments, store = _blind_claim(tmp_path)
    before = decide(store)
    assert before.accepted and before.decision.decision == "covered"
    shutil.rmtree(attachments)
    assert not attachments.exists()
    after = decide(store)
    assert after.accepted and after.decision == before.decision


def test_blind_with_file_access_raising(tmp_path, no_io, monkeypatch):
    _, store = _blind_claim(tmp_path)
    reference = decide(store).decision
    calls = no_io()
    try:
        with pytest.raises(AssertionError):  # the patch is live
            Path(__file__).read_text(encoding="utf-8")
        with pytest.raises(AssertionError):
            open(__file__, encoding="utf-8")
        calls.clear()
        decision = adjudicate(store)
        report = validate_citations(decision, store)
        outcome = decide(store)
    finally:
        monkeypatch.undo()
    assert calls == []
    assert report.valid and outcome.accepted and decision == reference == outcome.decision


def test_blind_on_every_dev_claim_with_file_access_raising(dev_stores, no_io, monkeypatch):
    references = {cid: decide(store, error_states=states).record() for cid, (store, states) in dev_stores.items()}
    calls = no_io()
    try:
        results = {cid: decide(store, error_states=states).record() for cid, (store, states) in dev_stores.items()}
    finally:
        monkeypatch.undo()
    assert calls == [] and results == references


def test_blind_with_attachments_removed_and_file_access_raising(tmp_path, no_io, monkeypatch):
    attachments, store = _blind_claim(tmp_path)
    reference = decide(store).decision
    shutil.rmtree(attachments)
    no_io()
    try:
        outcome = decide(store)
    finally:
        monkeypatch.undo()
    assert outcome.accepted and outcome.decision == reference


def test_skipped_raster_photo_routes_to_human_review():
    store = assessed(with_facts(
        fact("ev-image-photo-skipped", confidence=0.0, status="skipped", method="offline_no_vision_llm"),
    ))
    outcome = decide(store)
    assert outcome.accepted
    decision = outcome.decision
    assert decision.decision == CoverageDecision.UNDETERMINED
    assert decision.route == "human_review"
    assert decision.needs_human_review is True
    assert decision.review_reason == ReviewReason.MISSING_EVIDENCE
    assert "ev-image-photo-skipped" in decision.citations
    assert StatementKind.UNVERIFIED in kinds(decision)


def test_low_confidence_estimate_date_and_zones_route_to_human_review():
    for field_fact in (
        fact("ev-pdf-estimate-date", confidence=0.65, estimate_date="2026-11-18"),
        fact("ev-pdf-estimate-zones", confidence=0.65, zones=["portiere avant gauche"]),
    ):
        store = assessed(with_facts(field_fact))
        outcome = decide(store)
        assert outcome.accepted
        decision = outcome.decision
        assert decision.decision == CoverageDecision.UNDETERMINED
        assert decision.route == "human_review"
        assert decision.review_reason == ReviewReason.LOW_CONFIDENCE
        assert field_fact.evidence_id in decision.citations


def test_unverified_still_rejects_ok_image_citation():
    store = assessed(with_facts(
        fact("ev-image-left-side-damage", confidence=0.90, damaged=True, view="left_side",
             zones=["portiere avant gauche"]),
    ))
    statement = ExplanationStatement(
        statement="Photo unverified.", kind=StatementKind.UNVERIFIED, cites=["ev-image-left-side-damage"],
    )
    bogus = Decision(
        claim_id=store.claim_id, decision=CoverageDecision.UNDETERMINED, outcome="human_review",
        route="human_review", fraud_score=0.0, fraud_risk=FraudRisk.LOW, citations=["ev-image-left-side-damage"],
        confidence=0.9, needs_human_review=True, review_reason=ReviewReason.MISSING_EVIDENCE,
        explanation=statement.statement, reasoning=[statement],
    )
    report = validate_citations(bogus, store)
    assert not report.valid and CitationProblemCode.IRRELEVANT in report.codes()


def test_vision_confidence_image_never_auto_approves():
    store = assessed(with_facts(
        fact("ev-image-left-side-damage", confidence=0.65, damaged=True, view="left_side",
             zones=["portiere avant gauche"], method="vision_llm:qwen2.5vl"),
    ))
    outcome = decide(store)
    assert outcome.accepted
    decision = outcome.decision
    assert decision.decision == CoverageDecision.UNDETERMINED
    assert decision.route == "human_review"
    assert decision.needs_human_review is True
    assert decision.review_reason == ReviewReason.LOW_CONFIDENCE
    assert "ev-image-left-side-damage" in decision.citations
    assert StatementKind.LOW_CONFIDENCE in kinds(decision)


def test_skipped_raster_alongside_usable_svg_still_routes_to_human_review():
    store = assessed(with_facts(
        fact("ev-image-left-side-damage", confidence=0.90, damaged=True, view="left_side",
             zones=["portiere avant gauche"]),
        fact("ev-image-photo-skipped", confidence=0.0, status="skipped", method="offline_no_vision_llm"),
    ))
    outcome = decide(store)
    assert outcome.accepted
    decision = outcome.decision
    assert decision.decision == CoverageDecision.UNDETERMINED
    assert decision.route == "human_review"
    assert decision.needs_human_review is True
    assert "ev-image-photo-skipped" in decision.citations
    assert StatementKind.UNVERIFIED in kinds(decision)
