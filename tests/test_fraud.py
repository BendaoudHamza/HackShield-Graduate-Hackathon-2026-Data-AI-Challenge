import builtins
from datetime import date, timedelta
from pathlib import Path

import pytest

from vericlaim import fraud
from vericlaim.config import DATA_DIR
from vericlaim.consistency import audit_consistency
from vericlaim.contract.coverage import assess_coverage
from vericlaim.fraud import apply_fraud, replace_assessments, score_fraud
from vericlaim.models.decision import CoverageResult, FraudRisk, IssueSeverity
from vericlaim.models.evidence import ConsistencyStatus, Evidence, EvidenceStore
from vericlaim.pipeline import Extractor, Orchestrator
from vericlaim.pipeline.store import assemble_store_dict, is_provisional
from vericlaim.validation import validate_evidence_store

INCIDENT_DATE = date(2026, 11, 17)
INCIDENT_ID = "ev-form-incident-date"
AMOUNT_ID = "ev-form-declared-amount"
ESTIMATE_DATE_ID = "ev-pdf-estimate-date"
ESTIMATE_AMOUNT_ID = "ev-pdf-estimate-amount"
DESCRIPTION_ID = "ev-form-description"
POLICY_START_ID = "ev-policy-effective-from"
DECLARATION_ID = "ev-form-declared-at"


def fact(evidence_id, **attributes):
    source = evidence_id.split("-")[1]
    return Evidence(evidence_id=evidence_id, source_type="contract" if source == "policy" else source,
                    claim="Test fact", confidence=1, attributes=attributes)


def make_store(*evidences):
    return EvidenceStore.model_validate(assemble_store_dict("CLM-TEST", [
        fact(INCIDENT_ID, incident_date=INCIDENT_DATE.isoformat()), *evidences,
    ]))


def assert_signal(signal, name, weight, *ids):
    assert (signal.name, signal.weight, signal.evidence_ids) == (name, weight, list(ids))
    description = signal.description.lower()
    assert "signal" in description
    assert all(term not in description for term in ("fraudulent", "guilty", "proof of fraud"))


@pytest.mark.parametrize("estimate_date, score", [("2026-11-16", 0.35), ("2026-11-17", 0.0), ("2026-11-18", 0.0)])
def test_estimate_before_incident(estimate_date, score):
    estimate_id = f"{ESTIMATE_DATE_ID}-d2-v2"
    store = make_store(fact(estimate_id, estimate_date=estimate_date))
    result = score_fraud(store)
    assert result.score == score
    if score:
        assert result.risk == FraudRisk.MEDIUM
        signal, = result.signals
        assert_signal(signal, "estimate_before_incident", 0.35, INCIDENT_ID, estimate_id)
    else:
        assert result.risk == FraudRisk.LOW and result.signals == []


@pytest.mark.parametrize("declared, estimate, score", [
    (150, 100, 0.0), (151, 100, 0.30), (67, 100, 0.0), (66, 100, 0.30),
    (100, 0, 0.30), (100, -1, 0.30), (100, True, 0.0), (True, 100, 0.0),
])
def test_material_amount_mismatch(declared, estimate, score):
    estimate_id = f"{ESTIMATE_AMOUNT_ID}-v2"
    store = make_store(fact(AMOUNT_ID, amount_eur=declared), fact(estimate_id, amount_eur=estimate))
    result = score_fraud(store)
    assert result.score == score
    if score:
        assert result.risk == FraudRisk.MEDIUM
        signal, = result.signals
        assert_signal(signal, "amount_mismatch", 0.30, AMOUNT_ID, estimate_id)
    else:
        assert result.risk == FraudRisk.LOW and result.signals == []


@pytest.mark.parametrize("target, image_id, score", [
    (fact(DESCRIPTION_ID, description="Front impact"), "ev-image-front-bumper-clear", 0.15),
    (fact("ev-pdf-estimate-zones", zones=["front bumper"]), "ev-image-rear-bumper-damage", 0.15),
    (fact("ev-pdf-estimate-zones", zones=["left door"]), "ev-image-front-bumper-clear", 0.0),
])
def test_image_signal_requires_contradiction(target, image_id, score):
    result = score_fraud(make_store(target, fact(image_id)))
    assert result.score == score and result.risk == FraudRisk.LOW
    if score:
        signal, = result.signals
        assert_signal(signal, "damage_not_visible", 0.15, target.evidence_id, image_id)
    else:
        assert result.signals == []


@pytest.mark.parametrize("age, score", [(-1, 0.0), (0, 0.10), (29, 0.10), (30, 0.0)])
def test_recent_policy_boundary(age, score):
    effective_from = INCIDENT_DATE - timedelta(days=age)
    result = score_fraud(make_store(fact(POLICY_START_ID, effective_from=effective_from.isoformat())))
    assert result.score == score and result.risk == FraudRisk.LOW
    if score:
        signal, = result.signals
        assert_signal(signal, "recent_policy", 0.10, INCIDENT_ID, POLICY_START_ID)
    else:
        assert result.signals == []


@pytest.mark.parametrize("delay, score", [(-1, 0.0), (0, 0.0), (30, 0.0), (31, 0.10)])
def test_late_declaration_boundary(delay, score):
    declaration = INCIDENT_DATE + timedelta(days=delay)
    result = score_fraud(make_store(fact(DECLARATION_ID, declared_at=f"{declaration.isoformat()}T23:59:59Z")))
    assert result.score == score and result.risk == FraudRisk.LOW
    if score:
        signal, = result.signals
        assert_signal(signal, "late_declaration", 0.10, INCIDENT_ID, DECLARATION_ID)
    else:
        assert result.signals == []


@pytest.mark.parametrize("score, risk", [(0.2999, FraudRisk.LOW), (0.30, FraudRisk.MEDIUM),
                                         (0.5999, FraudRisk.MEDIUM), (0.60, FraudRisk.HIGH)])
def test_risk_bands(score, risk):
    assert fraud._risk_band(score) == risk


def test_each_named_signal_scores_once_and_total_is_capped(monkeypatch):
    store = make_store(
        fact(ESTIMATE_DATE_ID, estimate_date="2026-11-16"),
        fact(f"{ESTIMATE_DATE_ID}-v2", estimate_date="2026-11-15"),
        fact(AMOUNT_ID, amount_eur=9800),
        fact(ESTIMATE_AMOUNT_ID, amount_eur=1850),
        fact(f"{ESTIMATE_AMOUNT_ID}-d2", amount_eur=1900),
        fact(DESCRIPTION_ID, description="Front impact"),
        fact("ev-pdf-estimate-zones", zones=["front bumper"]),
        fact("ev-image-front-bumper-clear"),
        fact(POLICY_START_ID, effective_from="2026-11-16"),
        fact(DECLARATION_ID, declared_at="2026-12-18T00:00:00+00:00"),
    )
    consistency, coverage = audit_consistency(store), assess_coverage(store)
    result = score_fraud(store, consistency, coverage)
    assert result.score == 1.0 and result.risk == FraudRisk.HIGH
    assert [signal.name for signal in result.signals] == [
        "estimate_before_incident", "amount_mismatch", "damage_not_visible", "recent_policy", "late_declaration",
    ]
    assert all(set(signal.evidence_ids) <= store.ids() for signal in result.signals)
    assert result == score_fraud(store.model_copy(update={"claim_id": "CLM-SYN-004"}))

    monkeypatch.setattr(fraud, "WEIGHT_ESTIMATE_BEFORE_INCIDENT", 0.45)
    capped = score_fraud(store, consistency, coverage)
    assert sum(signal.weight for signal in capped.signals) > 1.0
    assert capped.score == 1.0 and capped.risk == FraudRisk.HIGH


@pytest.mark.parametrize("missing", ["description", "damage-photo", "repair-estimate"])
def test_required_missing_marker_keeps_partial_signals(missing):
    store = make_store(fact(f"ev-form-missing-{missing}", status="missing"),
                       fact(ESTIMATE_DATE_ID, estimate_date="2026-11-16"))
    result = score_fraud(store, coverage=CoverageResult(policy_found=True))
    assert result.score == 0.35 and result.risk == FraudRisk.UNKNOWN
    signal, = result.signals
    assert_signal(signal, "estimate_before_incident", 0.35, INCIDENT_ID, ESTIMATE_DATE_ID)


def test_provided_c03_marks_risk_unknown():
    result = score_fraud(make_store(), coverage=CoverageResult(policy_found=True, applicable_clauses=["C-03"]))
    assert result.score == 0.0 and result.risk == FraudRisk.UNKNOWN and result.signals == []


@pytest.mark.parametrize("failed_id, replacements, risk", [
    ("ev-pdf-document-d2", (), FraudRisk.UNKNOWN),
    ("ev-pdf-document-d2", (fact(ESTIMATE_AMOUNT_ID, amount_eur=1850),), FraudRisk.UNKNOWN),
    ("ev-pdf-document-d2", (fact(ESTIMATE_AMOUNT_ID, amount_eur=1850),
                            fact(ESTIMATE_DATE_ID, estimate_date="2026-11-18")), FraudRisk.LOW),
    (f"{ESTIMATE_DATE_ID}-v2", (), FraudRisk.UNKNOWN),
    (f"{ESTIMATE_DATE_ID}-v2", (fact(ESTIMATE_DATE_ID, estimate_date="2026-11-18", status="low_quality"),),
     FraudRisk.LOW),
    (f"{ESTIMATE_AMOUNT_ID}-d2-v2", (), FraudRisk.UNKNOWN),
    (f"{ESTIMATE_AMOUNT_ID}-d2-v2", (fact(ESTIMATE_AMOUNT_ID, amount_eur=True),), FraudRisk.UNKNOWN),
    (f"{ESTIMATE_AMOUNT_ID}-d2-v2", (fact(ESTIMATE_AMOUNT_ID, amount_eur=1850),), FraudRisk.LOW),
])
def test_unreadable_estimate_requires_no_usable_replacement(failed_id, replacements, risk):
    store = make_store(fact("ev-pdf-document", status="ok"), fact(failed_id, status="extraction_failed"),
                       *replacements)
    result = score_fraud(store, coverage=CoverageResult(policy_found=True))
    assert result.score == 0.0 and result.risk == risk and result.signals == []


def test_exclusion_takes_priority_over_missing_evidence_and_signals():
    store = make_store(fact("ev-form-incident-type", incident_type="mechanical_failure"),
                       fact("ev-form-missing-description", status="missing", missing="description"),
                       fact(ESTIMATE_DATE_ID, estimate_date="2026-11-16"))
    result = score_fraud(store)
    assert result.score == 0.0 and result.risk == FraudRisk.LOW and result.signals == []


@pytest.fixture(scope="module")
def pipeline_stores():
    orchestrator = Orchestrator()
    cases = orchestrator.process_file(DATA_DIR / "synthetic-dataset" / "claims.json")
    cases += orchestrator.process_file(DATA_DIR / "sample-claim" / "claim.json")
    assert all(case.evidence_store is not None for case in cases)
    return {case.claim_id: case.evidence_store for case in cases}


@pytest.mark.parametrize("claim_id, status, score, risk, names", [
    ("CLM-SYN-001", ConsistencyStatus.CONSISTENT, 0.0, FraudRisk.LOW, []),
    ("CLM-SYN-002", ConsistencyStatus.AMBIGUOUS, 0.0, FraudRisk.UNKNOWN, []),
    ("CLM-SYN-003", ConsistencyStatus.INCONSISTENT, 0.65, FraudRisk.HIGH,
     ["estimate_before_incident", "amount_mismatch"]),
    ("CLM-SYN-004", ConsistencyStatus.INCONSISTENT, 0.0, FraudRisk.LOW, []),
    ("CLM-DEMO-001", ConsistencyStatus.AMBIGUOUS, 0.0, FraudRisk.LOW, []),
])
def test_pipeline_claims(pipeline_stores, claim_id, status, score, risk, names):
    store = pipeline_stores[claim_id]
    consistency = audit_consistency(store)
    result = score_fraud(store, consistency)
    assert consistency.status == status
    assert (result.score, result.risk, [signal.name for signal in result.signals]) == (score, risk, names)
    assert all(set(issue.evidence_ids) <= store.ids() for issue in consistency.issues)
    assert all(set(signal.evidence_ids) <= store.ids() for signal in result.signals)
    updated = replace_assessments(store, consistency, result)
    assert validate_evidence_store(updated) == updated
    assert is_provisional(store) and not is_provisional(updated)


def test_official_incomplete_claim_with_conflicting_image():
    image_id = "ev-image-front-bumper-clear"
    image_extractor = Extractor("image_analysis", lambda intake: [fact(image_id)])
    cases = Orchestrator(image_extractor=image_extractor).process_file(DATA_DIR / "synthetic-dataset" / "claims.json")
    case = next(case for case in cases if case.claim_id == "CLM-SYN-002")
    store = case.evidence_store
    assert store is not None and image_id in store.ids()
    consistency = audit_consistency(store)
    assert consistency.status == ConsistencyStatus.INCONSISTENT
    assert any(issue.severity == IssueSeverity.MATERIAL and issue.evidence_ids == [DESCRIPTION_ID, image_id]
               for issue in consistency.issues)
    result = score_fraud(store, consistency)
    assert result.score == 0.15 and result.risk == FraudRisk.UNKNOWN
    signal, = result.signals
    assert_signal(signal, "damage_not_visible", 0.15, DESCRIPTION_ID, image_id)


def test_official_excluded_claim_keeps_anomalies(pipeline_stores):
    store = pipeline_stores["CLM-SYN-004"]
    consistency = audit_consistency(store)
    result = score_fraud(store, consistency)
    updated = replace_assessments(store, consistency, result)
    assert result.score == 0.0 and result.risk == FraudRisk.LOW and result.signals == []
    pairs = {tuple(issue.evidence_ids) for issue in consistency.issues if issue.severity == IssueSeverity.MATERIAL}
    assert (AMOUNT_ID, ESTIMATE_AMOUNT_ID) in pairs
    assert ("ev-form-incident-type", "ev-pdf-estimate-zones") in pairs
    assert any(AMOUNT_ID in issue and ESTIMATE_AMOUNT_ID in issue for issue in updated.consistency.issues)
    assert any("ev-form-incident-type" in issue and "ev-pdf-estimate-zones" in issue
               for issue in updated.consistency.issues)


@pytest.mark.parametrize("filename, estimate_date, status, score, risk", [
    ("repair-estimate.pdf", "2026-11-18", ConsistencyStatus.CONSISTENT, 0.0, FraudRisk.LOW),
    ("repair-estimate-backdated.pdf", "2026-11-16", ConsistencyStatus.INCONSISTENT, 0.35, FraudRisk.MEDIUM),
])
def test_team_pdf_fixtures_through_pipeline(filename, estimate_date, status, score, risk):
    case = Orchestrator().process_claim({
        "claim_id": "CLM-PDF-TEST",
        "policy_id": "POL-SYN-AUTO-001",
        "incident": {"date": INCIDENT_DATE.isoformat(), "type": "collision", "description": "Left side impact"},
        "estimated_amount_eur": 1850,
        "attachments": [filename, "../sample-claim/damage-left-side.svg"],
    }, base_dir=DATA_DIR / "team-fixtures")
    store = case.evidence_store
    assert store is not None
    estimate = store.get(ESTIMATE_DATE_ID)
    assert estimate is not None and estimate.attributes["estimate_date"] == estimate_date
    consistency = audit_consistency(store)
    result = score_fraud(store, consistency)
    assert consistency.status == status
    assert (result.score, result.risk) == (score, risk)
    if score:
        signal, = result.signals
        assert_signal(signal, "estimate_before_incident", 0.35, INCIDENT_ID, ESTIMATE_DATE_ID)
    else:
        assert result.signals == []


def test_apply_fraud_and_atomic_replacement_are_non_mutating():
    store = make_store(fact(ESTIMATE_DATE_ID, estimate_date="2026-11-16"))
    consistency, result = audit_consistency(store), score_fraud(store)
    updated_fraud = apply_fraud(store, result)
    updated = replace_assessments(store, consistency, result)
    assert updated_fraud is not store and updated is not store
    assert updated_fraud.fraud == updated.fraud == result.to_store() != store.fraud
    assert updated_fraud.consistency == store.consistency
    assert updated.consistency == consistency.to_store() != store.consistency
    assert updated.evidences == store.evidences and updated.claim_id == store.claim_id
    assert is_provisional(store) and not is_provisional(updated)
    assert validate_evidence_store(updated) == updated


def test_assessment_functions_do_not_read_disk(monkeypatch):
    store = make_store(fact(ESTIMATE_DATE_ID, estimate_date="2026-11-16"))

    def reject_io(*args, **kwargs):
        raise AssertionError("Assessment attempted file I/O")

    with monkeypatch.context() as patch:
        patch.setattr(builtins, "open", reject_io)
        patch.setattr(Path, "read_text", reject_io)
        patch.setattr(Path, "read_bytes", reject_io)
        consistency = audit_consistency(store)
        result = score_fraud(store)
        updated = replace_assessments(store, consistency, result)

    assert consistency.status == ConsistencyStatus.INCONSISTENT
    assert result.score == 0.35 and result.risk == FraudRisk.MEDIUM
    assert not is_provisional(updated)
