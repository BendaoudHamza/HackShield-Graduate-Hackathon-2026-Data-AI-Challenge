"""S6 tests: fraud aggregator (each signal alone, the four reference cases, the two override
rules) and the consistency agent that feeds it.

Stores are built by hand (BUILD_GUIDE S10: "start early using fake stores"), mirroring the
evidence the specialist agents emit for the reference cases. Form-evidence attribute names
(``declared_amount_eur``, ``description`` ...) follow what the contract agent already reads.
"""

from __future__ import annotations

import math
import re

import pytest

from vericlaim.agents.consistency_agent import audit, zones_match
from vericlaim.agents.fraud_agent import (
    BASE_RISK,
    HIGH_AMOUNT_EUR,
    SIGNAL_WEIGHTS,
    aggregate,
    combine,
)
from vericlaim.schemas import (
    FRAUD_HIGH_THRESHOLD,
    FRAUD_MEDIUM_THRESHOLD,
    Evidence,
    EvidenceStore,
    FraudAssessment,
)

# --------------------------------------------------------------------------- #
# Store builder
# --------------------------------------------------------------------------- #

LEFT_ZONE = "portiere avant gauche"
ESTIMATE_ZONES = ["aile avant gauche", "portiere avant gauche"]
NEUTRAL = "Choc lateral lors d'un stationnement."


def _ev(eid: str, source_type: str, claim: str, attrs: dict, conf: float = 1.0) -> Evidence:
    return Evidence(evidence_id=eid, source_type=source_type, claim=claim, confidence=conf, attributes=attrs)


def make_store(
    *,
    claim_id: str = "CLM-T",
    incident_type: str | None = "collision",
    incident_date: str = "2026-11-17",
    declared: float = 1850,
    estimate: float | None = 1850,
    estimate_date: str = "2026-11-18",
    estimate_zones: list[str] | None = None,
    description: str = NEUTRAL,
    image: str | None = "damage",  # "damage" | "clear" | "unverified" | None
    severity: str = "moderate",
    image_zone: str | None = LEFT_ZONE,
    in_period: bool | None = True,
    covers: bool | None = True,
) -> EvidenceStore:
    s = EvidenceStore(claim_id=claim_id)
    s.add(_ev("ev-form-incident-date", "form", "Date du sinistre.", {"incident_date": incident_date}))
    if incident_type:
        s.add(_ev("ev-form-incident-type", "form", "Type de sinistre.", {"incident_type": incident_type}))
    s.add(_ev("ev-form-declared-amount", "form", "Montant declare.", {"declared_amount_eur": declared}))
    s.add(
        _ev(
            "ev-form-description",
            "form",
            "Description du sinistre.",
            {"description": description, "description_provided": bool(description)},
        )
    )
    s.add(
        _ev(
            "ev-policy-period",
            "form",
            "Periode de la police.",
            {"incident_date": incident_date, "period_known": True, "incident_in_policy_period": in_period},
        )
    )
    s.add(
        _ev(
            "ev-policy-coverage",
            "form",
            "Garanties de la police.",
            {"incident_type": incident_type or "", "coverage_includes_incident_type": covers},
        )
    )
    s.add(_ev("ev-policy-deductible", "form", "Franchise.", {"deductible_eur": 300}))

    if estimate is None:
        s.add(
            _ev(
                "ev-pdf-missing-estimate",
                "pdf",
                "Aucun devis n'est joint.",
                {"missing": True, "reason": "not_attached", "low_quality": False},
            )
        )
    else:
        zones = estimate_zones if estimate_zones is not None else ESTIMATE_ZONES
        s.add(_ev("ev-pdf-estimate-amount", "pdf", "Total du devis.", {"amount_eur": estimate}, 0.99))
        s.add(_ev("ev-pdf-estimate-date", "pdf", "Date du devis.", {"estimate_date": estimate_date}, 0.99))
        s.add(_ev("ev-pdf-estimate-zone", "pdf", "Zone du devis.", {"zone": " et ".join(zones), "zones": zones}, 0.99))

    if image == "damage":
        s.add(
            _ev(
                "ev-image-left-side-damage",
                "image",
                "Zone endommagee visible.",
                {
                    "damage": True,
                    "zone": image_zone,
                    "zones": [image_zone] if image_zone else [],
                    "view": "side",
                    "area_ratio": 0.02,
                    "severity": severity,
                    "method": "svg-geometry",
                },
                0.9,
            )
        )
    elif image == "clear":
        s.add(
            _ev(
                "ev-image-front-bumper-clear",
                "image",
                "Aucun dommage visible.",
                {"damage": False, "zone": None, "view": "front", "severity": "none", "method": "svg-geometry"},
                0.9,
            )
        )
    elif image == "unverified":
        s.add(
            _ev(
                "ev-image-front-bumper-unverified",
                "image",
                "Image non verifiable.",
                {"damage": None, "view": "front", "low_quality": True},
                0.3,
            )
        )
    return s


# The four reference cases (BUILD_GUIDE 1.2). Same shared estimate: 1850 EUR, dated 2026-11-18.
def case_001() -> EvidenceStore:
    return make_store(claim_id="CLM-SYN-001")


def case_002() -> EvidenceStore:
    return make_store(
        claim_id="CLM-SYN-002",
        incident_date="2026-11-20",
        declared=4200,
        estimate=None,
        image="clear",
    )


def case_003() -> EvidenceStore:
    return make_store(
        claim_id="CLM-SYN-003",
        incident_date="2026-11-25",
        declared=9800,
        description="major damage, alleged overnight incident",
    )


def case_004() -> EvidenceStore:
    return make_store(
        claim_id="CLM-SYN-004",
        incident_type="mechanical_failure",
        incident_date="2026-11-28",
        declared=3100,
        image=None,
        covers=False,
        description="Panne moteur sur la route.",
    )


def run(store: EvidenceStore) -> FraudAssessment:
    aggregate(store)
    return store.fraud


def codes(store: EvidenceStore) -> set[str]:
    return {s.code for s in store.fraud.signal_details}


# --------------------------------------------------------------------------- #
# Formula
# --------------------------------------------------------------------------- #


def test_weights_are_the_documented_starting_values():
    assert SIGNAL_WEIGHTS == {
        "estimate_before_incident": 0.35,
        "amount_mismatch": 0.35,
        "severity_mismatch": 0.20,
        "overnight_unwitnessed": 0.10,
        "high_amount": 0.10,
        "damage_not_visible": 0.15,
    }
    assert BASE_RISK == 0.05


def test_combine_matches_the_documented_formula():
    assert combine([]) == pytest.approx(0.05)
    assert combine([0.35]) == pytest.approx(1 - 0.95 * 0.65)
    assert combine([0.35, 0.35, 0.20]) == pytest.approx(1 - 0.95 * 0.65 * 0.65 * 0.80)


def test_many_weak_signals_stay_below_certainty():
    assert combine(list(SIGNAL_WEIGHTS.values())) < 1.0


# --------------------------------------------------------------------------- #
# Each signal in isolation: the clean baseline has none, one change adds exactly one
# --------------------------------------------------------------------------- #


def test_baseline_has_no_signal():
    store = make_store()
    run(store)
    assert store.fraud.signals == []
    assert store.fraud.score == pytest.approx(BASE_RISK)
    assert store.fraud.risk_level == "low"


ISOLATED = [
    ("estimate_before_incident", dict(estimate_date="2026-11-10")),
    ("amount_mismatch", dict(declared=3000)),  # 3000 / 1850 = 1.62 (< high-amount threshold)
    ("severity_mismatch", dict(description="Dommages majeurs sur la portiere.")),
    ("overnight_unwitnessed", dict(description="Vehicule percute pendant la nuit.")),
    ("high_amount", dict(declared=6000, estimate=6000)),
    ("damage_not_visible", dict(image="clear")),
]


@pytest.mark.parametrize(("code", "change"), ISOLATED, ids=[c for c, _ in ISOLATED])
def test_signal_fires_alone(code, change):
    store = make_store(**change)
    run(store)
    assert codes(store) == {code}
    detail = store.fraud.signal_details[0]
    assert detail.weight == SIGNAL_WEIGHTS[code]
    assert detail.informational is False
    assert detail.reason
    assert detail.evidence_ids and all(store.get(i) is not None for i in detail.evidence_ids)
    assert store.fraud.score == pytest.approx(combine([SIGNAL_WEIGHTS[code]]), abs=1e-4)
    assert store.fraud.signals == [code]


def test_amount_ratio_threshold_is_strict():
    exactly = make_store(declared=2775, estimate=1850)  # ratio 1.5
    run(exactly)
    assert "amount_mismatch" not in codes(exactly)
    just_over = make_store(declared=2800, estimate=1850)  # ratio 1.51
    run(just_over)
    assert "amount_mismatch" in codes(just_over)


def test_under_declaration_is_not_a_signal():
    store = make_store(declared=1000, estimate=1850)
    run(store)
    assert "amount_mismatch" not in codes(store)


def test_high_amount_threshold_is_strict():
    at = make_store(declared=HIGH_AMOUNT_EUR, estimate=HIGH_AMOUNT_EUR)
    run(at)
    assert "high_amount" not in codes(at)


def test_estimate_dated_same_day_is_not_a_signal():
    store = make_store(estimate_date="2026-11-17")
    run(store)
    assert "estimate_before_incident" not in codes(store)


def test_severity_mismatch_needs_a_photo_below_major():
    store = make_store(description="Dommages majeurs.", severity="major")
    run(store)
    assert "severity_mismatch" not in codes(store)


@pytest.mark.parametrize(
    "text",
    [
        "Pas de dommage majeur, simple rayure.",
        "no major damage, a scratch",
        "Dommages sans gravite apparente.",
    ],
)
def test_negated_wording_is_not_a_signal(text):
    store = make_store(description=text)
    run(store)
    assert "severity_mismatch" not in codes(store)


@pytest.mark.parametrize(
    "text",
    [
        "Accident survenu pendant la nuit, un temoin a appele la police.",
        "overnight incident, witness gave a statement",
    ],
)
def test_a_witness_mention_cancels_overnight_unwitnessed(text):
    store = make_store(description=text)
    run(store)
    assert "overnight_unwitnessed" not in codes(store)


@pytest.mark.parametrize("text", ["Choc de nuit, sans temoin.", "overnight, no witness"])
def test_explicit_absence_of_witness_still_fires(text):
    store = make_store(description=text)
    run(store)
    assert "overnight_unwitnessed" in codes(store)


def test_damage_not_visible_needs_a_collision_and_a_conclusive_photo():
    unverified = make_store(image="unverified")
    run(unverified)
    assert "damage_not_visible" not in codes(unverified)  # cannot tell is not "no damage"

    mech = make_store(incident_type="mechanical_failure", image="clear", covers=False)
    run(mech)
    assert "damage_not_visible" not in codes(mech)


# --------------------------------------------------------------------------- #
# The four reference cases
# --------------------------------------------------------------------------- #


def test_case_001_low():
    store = case_001()
    run(store)
    assert store.fraud.score < 0.15
    assert store.fraud.risk_level == "low"
    assert store.fraud.signals == []


def test_case_002_unknown_and_missing_file_adds_no_signal():
    store = case_002()
    run(store)
    assert store.fraud.risk_level == "unknown"
    assert store.fraud.evidence_insufficient is True
    # Nothing that needs the estimate may appear: the gap itself is not a signal.
    assert not codes(store) & {"estimate_before_incident", "amount_mismatch", "severity_mismatch"}
    # What exists (a front photo with no visible damage) is reported, and only that.
    assert codes(store) == {"damage_not_visible"}
    assert store.fraud.score == pytest.approx(combine([0.15]), abs=1e-4)
    assert all(not s.informational for s in store.fraud.signal_details)


def test_case_003_high_with_at_least_three_signals():
    store = case_003()
    run(store)
    assert store.fraud.risk_level == "high"
    assert store.fraud.score >= FRAUD_HIGH_THRESHOLD
    assert len(store.fraud.signals) >= 3
    assert codes(store) == {
        "estimate_before_incident",
        "amount_mismatch",
        "severity_mismatch",
        "overnight_unwitnessed",
        "high_amount",
    }
    assert store.fraud.score == pytest.approx(combine([0.35, 0.35, 0.20, 0.10, 0.10]), abs=1e-4)
    assert all(not s.informational for s in store.fraud.signal_details)


def test_case_004_low_signals_informational():
    store = case_004()
    run(store)
    assert store.fraud.risk_level == "low"
    assert store.fraud.score < FRAUD_MEDIUM_THRESHOLD
    # The mismatch (3100 vs 1850) is still reported, but flagged informational.
    assert "amount_mismatch" in codes(store)
    assert store.fraud.signal_details and all(s.informational for s in store.fraud.signal_details)
    assert store.fraud.evidence_insufficient is False


# --------------------------------------------------------------------------- #
# Critical rule 1: missing evidence is not fraud
# --------------------------------------------------------------------------- #


def test_missing_estimate_never_raises_the_level_above_unknown():
    store = make_store(estimate=None, declared=9800, description="major damage, overnight")
    run(store)
    assert store.fraud.risk_level == "unknown"
    assert not codes(store) & {"estimate_before_incident", "amount_mismatch"}


def test_images_attached_but_unusable_is_unknown():
    store = make_store(image="unverified")
    run(store)
    assert store.fraud.risk_level == "unknown"


def test_no_photo_attached_is_not_insufficient():
    store = make_store(image=None)  # photos are optional (case 004 has none)
    run(store)
    assert store.fraud.risk_level == "low"


def test_empty_store_is_unknown_not_low():
    store = EvidenceStore(claim_id="CLM-EMPTY")
    run(store)
    assert store.fraud.risk_level == "unknown"


# --------------------------------------------------------------------------- #
# Critical rule 2: exclusion comes before fraud review
# --------------------------------------------------------------------------- #


def test_excluded_by_contract_assessment_evidence():
    store = make_store(declared=9800, description="major damage, alleged overnight incident")
    store.add(
        _ev(
            "ev-contract-coverage-assessment",
            "contract",
            "Sinistre exclu.",
            {"status": "excluded", "reasons": ["x"]},
        )
    )
    run(store)
    assert store.fraud.risk_level == "low"
    assert store.fraud.score == pytest.approx(BASE_RISK)
    assert store.fraud.signal_details and all(s.informational for s in store.fraud.signal_details)


def test_contract_assessment_overrides_the_fallback():
    # Policy evidence alone would say "excluded"; an explicit "eligible" assessment wins.
    store = make_store(declared=9800, in_period=False)
    store.add(_ev("ev-contract-coverage-assessment", "contract", "Eligible.", {"status": "eligible"}))
    run(store)
    assert codes(store) == {"amount_mismatch", "high_amount"}
    assert store.fraud.risk_level == "medium"  # 1 - 0.95 * 0.65 * 0.90 = 0.444
    assert all(not s.informational for s in store.fraud.signal_details)


def test_excluded_when_outside_policy_period_without_assessment():
    store = make_store(declared=9800, in_period=False)
    run(store)
    assert store.fraud.risk_level == "low"
    assert all(s.informational for s in store.fraud.signal_details)


def test_exclusion_wins_over_missing_estimate():
    store = make_store(incident_type="mechanical_failure", covers=False, estimate=None, image=None)
    run(store)
    assert store.fraud.risk_level == "low"
    assert store.fraud.evidence_insufficient is False


def test_mechanical_failure_covered_by_another_guarantee_is_not_excluded():
    store = make_store(incident_type="mechanical_failure", covers=True, declared=9800, image=None)
    run(store)
    assert all(not s.informational for s in store.fraud.signal_details)


# --------------------------------------------------------------------------- #
# Output contract
# --------------------------------------------------------------------------- #

ACCUSATION = re.compile(
    r"fraud|fraude|frauduleu|suspect|mensong|menteur|\bfaux\b|falsif|escroc|tromp|accus|forg|\blie\b|cheat|fake",
    re.IGNORECASE,
)


@pytest.mark.parametrize("build", [case_001, case_002, case_003, case_004])
def test_reasons_are_neutral(build):
    store = build()
    run(store)
    for signal in store.fraud.signal_details:
        assert not ACCUSATION.search(signal.reason), signal.reason
        assert not ACCUSATION.search(signal.code)


@pytest.mark.parametrize("build", [case_001, case_002, case_003, case_004])
def test_signals_cite_existing_evidence_and_match_details(build):
    store = build()
    run(store)
    assert store.fraud.signals == [s.code for s in store.fraud.signal_details]
    for s in store.fraud.signal_details:
        assert s.evidence_ids
        assert set(s.evidence_ids) <= store.ids()


def test_aggregate_is_idempotent_and_round_trips():
    store = case_003()
    run(store)
    first = store.fraud.model_dump()
    aggregate(store)
    assert store.fraud.model_dump() == first
    clone = EvidenceStore.model_validate_json(store.model_dump_json())
    assert clone.fraud.risk_level == "high"
    assert math.isclose(clone.fraud.score, store.fraud.score)


def test_unassessed_store_defaults_to_unknown_until_aggregated():
    assert EvidenceStore(claim_id="X").fraud.risk_level == "unknown"


# --------------------------------------------------------------------------- #
# Consistency agent (feeds clause C-04 and the arbiter)
# --------------------------------------------------------------------------- #


def issue_codes(store: EvidenceStore) -> set[str]:
    return {i.split(":", 1)[0] for i in store.consistency.issues}


def test_consistency_001_consistent():
    store = case_001()
    audit(store)
    assert store.consistency.status == "consistent"
    assert store.consistency.issues == [] and store.consistency.details == []


def test_consistency_002_missing_estimate_and_photo_without_damage():
    store = case_002()
    audit(store)
    assert issue_codes(store) == {"estimate_missing", "damage_not_visible"}
    cats = {d.category for d in store.consistency.details}
    assert cats == {"completeness", "contradiction"}
    assert store.consistency.status == "ambiguous"  # no MAJOR contradiction: human review, not C-04


def test_consistency_003_inconsistent():
    store = case_003()
    audit(store)
    assert {"estimate_before_incident", "amount_mismatch"} <= issue_codes(store)
    assert store.consistency.status == "inconsistent"
    for d in store.consistency.details:
        assert set(d.evidence_ids) <= store.ids()


def test_consistency_004_amount_gap_is_reported():
    store = case_004()
    audit(store)
    assert "amount_mismatch" in issue_codes(store)
    assert store.consistency.status == "inconsistent"


def test_consistency_amount_tolerance_is_20_percent_of_the_estimate():
    ok = make_store(declared=2220, estimate=1850)  # exactly +20 %
    audit(ok)
    assert "amount_mismatch" not in issue_codes(ok)
    bad = make_store(declared=2300, estimate=1850)
    audit(bad)
    assert "amount_mismatch" in issue_codes(bad)
    under = make_store(declared=1400, estimate=1850)  # -24 %: also a gap
    audit(under)
    assert "amount_mismatch" in issue_codes(under)


def test_consistency_zone_mismatch_is_minor_contradiction():
    store = make_store(image_zone="portiere avant droite")
    audit(store)
    assert issue_codes(store) == {"zone_mismatch"}
    (detail,) = store.consistency.details
    assert (detail.category, detail.severity) == ("contradiction", "minor")
    assert store.consistency.status == "ambiguous"


def test_consistency_zone_match_ignores_accents_plural_and_synonyms():
    assert zones_match("portiere avant gauche", "aile avant gauche et portiere avant gauche".split(" et ")[1])
    assert zones_match("Porte avant gauche", "portiere avant gauche")
    assert not zones_match("portiere avant gauche", "portiere avant droite")
    assert not zones_match("", "portiere avant gauche")


def test_consistency_outside_policy_period_is_a_coverage_issue():
    store = make_store(in_period=False)
    audit(store)
    assert issue_codes(store) == {"incident_outside_policy_period"}
    assert store.consistency.details[0].category == "coverage"
    assert store.consistency.status == "ambiguous"


def test_consistency_quality_issues():
    store = make_store(image="unverified")
    audit(store)
    assert "low_quality" in issue_codes(store)
    assert store.consistency.status == "ambiguous"

    weak = make_store()
    weak.add(_ev("ev-pdf-estimate-reference", "pdf", "Reference.", {"reference": "D-1"}, 0.4))
    audit(weak)
    assert "low_confidence" in issue_codes(weak)

    errored = make_store()
    errored.add_error("extraction_failed", "image", "boom")
    audit(errored)
    assert any(i.startswith("extraction_failed") for i in errored.consistency.issues)


def test_consistency_integrity_issue_is_flagged():
    store = make_store()
    store.add(_ev("ev-pdf-integrity-issue", "pdf", "Texte a verifier.", {"integrity_issue": True}))
    audit(store)
    assert "integrity_issue" in issue_codes(store)


def test_consistency_empty_store_is_ambiguous_not_consistent():
    store = EvidenceStore(claim_id="X")
    audit(store)
    assert store.consistency.status == "ambiguous"
    assert issue_codes(store) == {"no_evidence"}


def test_consistency_is_idempotent():
    store = case_003()
    audit(store)
    first = store.consistency.model_dump()
    audit(store)
    assert store.consistency.model_dump() == first