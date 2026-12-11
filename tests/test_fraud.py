"""Tests for fraud signals and aggregation."""

import datetime as dt

import pytest
from support import synthetic_folder, synthetic_store

from vericlaim.contracts.claim import Policy
from vericlaim.contracts.evidence import Evidence, EvidenceStore
from vericlaim.fraud.aggregator import (
    BASE_SCORE,
    FraudStatus,
    aggregate,
    assess_fraud,
    band_for,
    incident_covered,
)
from vericlaim.fraud.signals import (
    FraudSignal,
    signal_amount_mismatch,
    signal_backdating,
    signal_report_delay,
    signal_severity_amount_mismatch,
    signal_unverified_circumstances,
    signal_zone_mismatch,
)


def _evidence(evidence_id: str, attributes: dict, source_type: str = "form") -> Evidence:
    return Evidence(
        evidence_id=evidence_id,
        source_type=source_type,
        claim="test evidence",
        confidence=1.0,
        attributes=attributes,
    )


def _store(*entries: Evidence) -> EvidenceStore:
    return EvidenceStore(claim_id="CLM-TEST-001", evidences=list(entries))


def test_aggregate_base_and_bands():
    assert aggregate([]) == (BASE_SCORE, "low")
    assert band_for(0.29) == "low"
    assert band_for(0.30) == "elevated"
    assert band_for(0.59) == "elevated"
    assert band_for(0.60) == "high"


def test_signal_contributions_are_bounded():
    signal = FraudSignal(
        signal_id="test",
        triggered=True,
        strength=1.0,
        weight=0.35,
        explanation="test",
    )
    untriggered = signal.model_copy(update={"triggered": False})

    assert signal.contribution == 0.35
    assert untriggered.contribution == 0.0
    score, _ = aggregate([signal])
    assert score <= 1.0


def test_amount_mismatch_signal():
    mismatched = _store(
        _evidence("ev-form-estimated-amount", {"amount_eur": 9800}),
        _evidence("ev-pdf-estimate-amount", {"amount_eur": 1850}, "pdf"),
    )
    coherent = _store(
        _evidence("ev-form-estimated-amount", {"amount_eur": 1850}),
        _evidence("ev-pdf-estimate-amount", {"amount_eur": 1850}, "pdf"),
    )

    triggered = signal_amount_mismatch(mismatched)
    quiet = signal_amount_mismatch(coherent)

    assert triggered.triggered is True
    assert triggered.strength == pytest.approx(0.8112, abs=1e-4)
    assert triggered.evidence_ids == [
        "ev-form-estimated-amount",
        "ev-pdf-estimate-amount",
    ]
    assert quiet.triggered is False


def test_severity_amount_signal():
    store = _store(
        _evidence(
            "ev-form-incident-description",
            {"description": "Major damage reported after an alleged incident."},
        ),
        _evidence("ev-pdf-estimate-amount", {"amount_eur": 1850}, "pdf"),
    )

    signal = signal_severity_amount_mismatch(store)

    assert signal.triggered is True
    assert signal.strength == 0.8


def test_unverified_circumstances_signal():
    store = _store(
        _evidence(
            "ev-form-incident-description",
            {"description": "Major damage after an alleged overnight incident."},
        )
    )

    signal = signal_unverified_circumstances(store)

    assert signal.triggered is True
    assert signal.strength == 1.0


def test_backdating_signal():
    policy = Policy(
        policy_id="POL-TEST",
        effective_from=dt.date(2026, 11, 20),
        effective_to=dt.date(2026, 12, 31),
        coverage=["collision_damage"],
        deductible_eur=300,
    )
    store = _store(
        _evidence("ev-form-incident-date", {"incident_date": "2026-11-23"})
    )

    signal = signal_backdating(store, policy)

    assert signal.triggered is True
    assert signal.strength == pytest.approx(0.5714, abs=1e-3)


def test_report_delay_signal():
    store = _store(
        _evidence("ev-form-incident-date", {"incident_date": "2026-11-01"}),
        _evidence(
            "ev-form-declared-at",
            {"declared_at": "2026-11-21T09:00:00"},
        ),
    )

    signal = signal_report_delay(store)

    assert signal.triggered is True
    assert signal.strength == pytest.approx(0.2, abs=1e-3)


def test_zone_mismatch_signal():
    store = _store(
        _evidence("ev-pdf-estimate-zone", {"zone": "pare-chocs avant"}, "pdf"),
        _evidence(
            "ev-image-side-front-left-door",
            {"zone": "front_left_door", "severity": "moderate"},
            "image",
        ),
    )

    signal = signal_zone_mismatch(store)

    assert signal.triggered is True
    assert signal.strength == 1.0


def test_incident_coverage_gate():
    covered_store = _store(
        _evidence("ev-form-incident-type", {"incident_type": "collision"})
    )
    excluded_store = _store(
        _evidence("ev-form-incident-type", {"incident_type": "mechanical_failure"})
    )
    policy = Policy(
        policy_id="POL-TEST",
        effective_from=dt.date(2026, 1, 1),
        effective_to=dt.date(2026, 12, 31),
        coverage=["collision_damage"],
        deductible_eur=300,
    )

    assert incident_covered(covered_store, policy) is True
    assert incident_covered(excluded_store, policy) is False
    assert incident_covered(excluded_store, None) is True


def test_assess_fraud_on_synthetic_001(synthetic_dir):
    store = synthetic_store(synthetic_dir, "CLM-SYN-001")
    policy = synthetic_folder(synthetic_dir, "CLM-SYN-001").policy

    assessment = assess_fraud(store, policy)

    assert assessment.status is FraudStatus.ASSESSABLE
    assert assessment.score == BASE_SCORE
    assert assessment.band == "low"
    assert assessment.triggered == []


def test_assess_fraud_on_synthetic_002(synthetic_dir):
    folder = synthetic_folder(synthetic_dir, "CLM-SYN-002")

    assessment = assess_fraud(synthetic_store(synthetic_dir, "CLM-SYN-002"), folder.policy)

    assert assessment.status is FraudStatus.INSUFFICIENT_DATA
    assert assessment.band == "unknown"
    assert "Donnees insuffisantes" in assessment.summary()[0]


def test_assess_fraud_on_synthetic_003(synthetic_dir):
    folder = synthetic_folder(synthetic_dir, "CLM-SYN-003")

    assessment = assess_fraud(synthetic_store(synthetic_dir, "CLM-SYN-003"), folder.policy)

    assert assessment.score == pytest.approx(0.6439, abs=1e-4)
    assert assessment.band == "high"
    assert {signal.signal_id for signal in assessment.triggered} == {
        "amount_mismatch",
        "severity_amount_mismatch",
        "unverified_circumstances",
    }


def test_assess_fraud_on_synthetic_004(synthetic_dir):
    folder = synthetic_folder(synthetic_dir, "CLM-SYN-004")

    assessment = assess_fraud(synthetic_store(synthetic_dir, "CLM-SYN-004"), folder.policy)

    assert assessment.status is FraudStatus.NOT_APPLICABLE
    assert assessment.score == BASE_SCORE
    assert assessment.band == "low"
    assert "hors garantie" in assessment.summary()[0]
