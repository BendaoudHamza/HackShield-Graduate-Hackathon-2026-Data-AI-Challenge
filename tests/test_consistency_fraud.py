"""Unit tests for the consistency auditor, the fraud aggregator and the arbiter rules on hand-built stores."""

from typing import Any

import pytest

from vericlaim.arbiter import decide
from vericlaim.consistency import apply_consistency, audit
from vericlaim.contract import load_contract
from vericlaim.facts import format_signal, parse_signal, risk_label
from vericlaim.fraud import WEIGHTS, apply_fraud, assess
from vericlaim.models import Consistency, Evidence, EvidenceStore, FraudAssessment, FraudSignal
from vericlaim.orchestrator import apply_assessments


def ev(evidence_id: str, source_type: str, **attributes: Any) -> Evidence:
    return Evidence(
        evidence_id=evidence_id, source_type=source_type, claim="x", confidence=0.9, attributes=attributes
    )


def make_store(**overrides: Any) -> EvidenceStore:
    """A clean, covered collision claim; `overrides` replace attributes by evidence id (None drops it)."""
    base: dict[str, tuple[str, dict[str, Any]]] = {
        "ev-form-incident-date": ("form", {"incident_date": "2026-11-17"}),
        "ev-form-incident-type": ("form", {"incident_type": "collision"}),
        "ev-form-declared-amount": ("form", {"declared_amount_eur": 1000}),
        "ev-form-description": ("form", {"present": True, "severity_words": [], "severity_hint": None}),
        "ev-pdf-estimate-amount": ("pdf", {"estimate_amount_eur": 1000}),
        "ev-pdf-estimate-date": ("pdf", {"estimate_date": "2026-11-18"}),
        "ev-pdf-estimate-zone": ("pdf", {"estimate_zone": "porte avant", "damage_category": "body"}),
        "ev-image-a": ("image", {"damaged": True, "severity": "moderate", "zone": "door"}),
        "ev-policy-period": ("contract", {"effective_from": "2026-01-01", "effective_to": "2026-12-31"}),
        "ev-policy-coverage": (
            "contract",
            {"coverage": ["collision_damage"], "coverage_key": "collision_damage"},
        ),
        "ev-policy-deductible": ("contract", {"deductible_eur": 200}),
    }
    evidences = []
    for evidence_id, (source_type, attrs) in base.items():
        if evidence_id in overrides and overrides[evidence_id] is None:
            continue
        evidences.append(ev(evidence_id, source_type, **{**attrs, **overrides.get(evidence_id, {})}))
    for extra_id, (source_type, attrs) in overrides.get("_extra", {}).items():
        evidences.append(ev(extra_id, source_type, **attrs))
    evidences += load_contract().to_evidences()
    store = EvidenceStore(
        claim_id="CLM-T",
        evidences=evidences,
        fraud=FraudAssessment(score=0, signals=[]),
        consistency=Consistency(status="consistent", issues=[]),
    )
    return apply_assessments(store)


CLAUSES = load_contract().as_dict()


def test_clean_store_is_covered_with_min_amount_minus_deductible() -> None:
    store = make_store(**{"ev-form-declared-amount": {"declared_amount_eur": 900}})
    d = decide(store, CLAUSES)
    assert (d.decision, d.route, d.rule_fired) == ("covered", "automatic", "R7_covered")
    assert d.eligible_amount_eur == 700  # min(1000, 900) - 200


def test_eligible_amount_floors_at_zero() -> None:
    store = make_store(**{"ev-policy-deductible": {"deductible_eur": 5000}})
    assert decide(store, CLAUSES).eligible_amount_eur == 0


def test_declared_before_incident_is_material() -> None:
    store = make_store(_extra={"ev-form-declared-at": ("form", {"declared_at": "2026-11-10T09:00:00Z"})})
    assert store.consistency.status == "inconsistent"
    assert any(
        "declared_before_incident" in i and "ev-form-declared-at" in i for i in store.consistency.issues
    )
    assert decide(store, CLAUSES).route == "fraud_review"


def test_late_declaration_is_minor_and_weighted() -> None:
    store = make_store(_extra={"ev-form-declared-at": ("form", {"declared_at": "2027-01-30T09:00:00Z"})})
    assert store.consistency.status == "ambiguous"
    result = assess(store)
    assert [s.name for s in result.signals] == ["late_declaration"]
    assert result.score == WEIGHTS["late_declaration"]
    d = decide(store, CLAUSES)
    assert (d.route, d.rule_fired) == ("human_review", "R6_human_review")
    assert "C-04" in d.citations


def test_early_incident_signal_without_contradiction() -> None:
    store = make_store(**{"ev-policy-period": {"effective_from": "2026-11-01"}})
    assert [s.name for s in assess(store).signals] == ["early_incident"]
    assert store.consistency.status == "consistent"
    assert decide(store, CLAUSES).route == "automatic"  # 0.10 alone stays low risk


def test_severity_words_vs_single_moderate_zone() -> None:
    store = make_store(**{"ev-form-description": {"severity_words": ["severe"], "severity_hint": "major"}})
    assert [s.name for s in assess(store).signals] == ["severity_mismatch"]
    assert store.consistency.status == "ambiguous"


def test_severity_words_with_two_damaged_zones_is_fine() -> None:
    store = make_store(
        **{"ev-form-description": {"severity_words": ["major"], "severity_hint": "major"}},
        _extra={"ev-image-b": ("image", {"damaged": True, "severity": "moderate", "zone": "bumper"})},
    )
    assert assess(store).signals == []


def test_collision_with_no_visible_damage_needs_evidence() -> None:
    store = make_store(**{"ev-image-a": {"damaged": False, "severity": "none"}})
    result = assess(store)
    assert "collision_no_visible_damage" in [s.name for s in result.signals]
    assert result.risk == "unknown"  # no image shows damage -> C-03 evidence missing
    d = decide(store, CLAUSES)
    assert (d.rule_fired, d.fraud_risk) == ("R4_missing_evidence", "unknown")


def test_not_in_coverage_cites_c01() -> None:
    store = make_store(**{"ev-policy-coverage": {"coverage": ["theft"]}})
    d = decide(store, CLAUSES)
    assert (d.decision, d.route, d.rule_fired) == ("not_covered", "automatic", "R2_not_in_coverage")
    assert "C-01" in d.citations


def test_unmapped_incident_type_goes_to_human_review() -> None:
    store = make_store(
        **{"ev-form-incident-type": {"incident_type": "flood"}, "ev-policy-coverage": {"coverage_key": None}}
    )
    assert decide(store, CLAUSES).rule_fired == "R3_coverage_unknown"


def test_missing_description_is_c03() -> None:
    store = make_store(**{"ev-form-description": {"present": False}})
    assert decide(store, CLAUSES).rule_fired == "R4_missing_evidence"


def test_score_is_capped_at_one() -> None:
    store = make_store(
        **{
            "ev-pdf-estimate-date": {"estimate_date": "2026-01-02"},
            "ev-form-declared-amount": {"declared_amount_eur": 9000},
            "ev-form-description": {"severity_words": ["major"], "severity_hint": "major"},
            "ev-policy-period": {"effective_from": "2026-11-01"},
        },
        _extra={"ev-form-declared-at": ("form", {"declared_at": "2027-02-01T00:00:00Z"})},
    )
    assert sum(s.weight for s in assess(store).signals) > 1.0
    assert store.fraud.score == 1.0
    assert decide(store, CLAUSES).fraud_risk == "high"


def test_mechanical_estimate_for_mechanical_failure_is_applicable() -> None:
    store = make_store(
        **{
            "ev-form-incident-type": {"incident_type": "mechanical_failure"},
            "ev-pdf-estimate-zone": {"estimate_zone": "moteur", "damage_category": "mechanical"},
            "ev-pdf-estimate-date": {"estimate_date": "2026-11-01"},
        }
    )
    assert "estimate_before_incident" in [s.name for s in assess(store).signals]
    assert decide(store, CLAUSES).rule_fired == "R2_excluded"  # exclusion still wins


@pytest.mark.parametrize(
    ("score", "missing", "label"),
    [
        (0.0, False, "low"),
        (0.24, False, "low"),
        (0.25, False, "medium"),
        (0.5, False, "high"),
        (0.9, True, "unknown"),
    ],
)
def test_risk_labels(score: float, missing: bool, label: str) -> None:
    assert risk_label(score, missing) == label


def test_signal_string_round_trip() -> None:
    sig = FraudSignal(
        name="amount_gap", weight=0.3, evidence_ids=["ev-a", "ev-b"], description="Risk indicator: x."
    )
    assert parse_signal(format_signal(sig)) == sig
    assert parse_signal("free text").name == "unparsed"


def test_apply_functions_write_and_validate() -> None:
    store = make_store(**{"ev-form-declared-amount": {"declared_amount_eur": 5000}})
    assert apply_consistency(store).consistency == audit(store)
    assert apply_fraud(store).fraud.score == pytest.approx(0.30)
