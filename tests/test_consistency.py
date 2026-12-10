import pytest

from vericlaim.consistency import apply_consistency, audit_consistency
from vericlaim.models.decision import IssueSeverity
from vericlaim.models.evidence import ConsistencyStatus, Evidence, EvidenceStore
from vericlaim.pipeline.store import assemble_store_dict, is_provisional
from vericlaim.validation import validate_evidence_store


def evidence(evidence_id, *, source=None, **attributes):
    if source is None:
        source = evidence_id.split("-")[1]
        if source == "policy":
            source = "contract"
    return Evidence(evidence_id=evidence_id, source_type=source, claim="Test fact", confidence=1,
                    attributes=attributes)


def audit(*evidences):
    store = EvidenceStore.model_validate(assemble_store_dict("CLM-TEST", list(evidences)))
    result = audit_consistency(store)
    assert all(set(issue.evidence_ids) <= store.ids() for issue in result.issues)
    return result


@pytest.mark.parametrize("estimate_date, status", [
    ("2026-11-16", ConsistencyStatus.INCONSISTENT),
    ("2026-11-17", ConsistencyStatus.CONSISTENT),
    ("2026-11-18", ConsistencyStatus.CONSISTENT),
])
def test_estimate_chronology(estimate_date, status):
    result = audit(evidence("ev-form-incident-date", incident_date="2026-11-17"),
                   evidence("ev-pdf-estimate-date-d2-v2", estimate_date=estimate_date))
    assert result.status == status
    if status == ConsistencyStatus.INCONSISTENT:
        issue, = result.issues
        assert issue.severity == IssueSeverity.MATERIAL
        assert issue.evidence_ids == ["ev-form-incident-date", "ev-pdf-estimate-date-d2-v2"]
        assert estimate_date in issue.description and "2026-11-17" in issue.description
    else:
        assert result.issues == []


@pytest.mark.parametrize("declared_at, material", [
    ("2026-11-16T23:59:00+01:00", True),
    ("2026-11-16", True),
    ("2026-11-17T00:00:00+01:00", False),
    ("2026-11-20T08:00:00", False),
    ("not-a-date", False),
])
def test_declaration_before_incident(declared_at, material):
    result = audit(evidence("ev-form-incident-date", incident_date="2026-11-17"),
                   evidence("ev-form-declared-at", declared_at=declared_at))
    if material:
        issue, = result.issues
        assert result.status == ConsistencyStatus.INCONSISTENT and issue.severity == IssueSeverity.MATERIAL
        assert issue.evidence_ids == ["ev-form-incident-date", "ev-form-declared-at"]
        assert issue.description == "Declaration date 2026-11-16 precedes incident date 2026-11-17."
    else:
        assert result.issues == [] and result.status == ConsistencyStatus.CONSISTENT


@pytest.mark.parametrize("declared, estimate, severity", [
    (100, 100, None),
    (115, 100, None),
    (116, 100, IssueSeverity.MINOR),
    (125, 100, IssueSeverity.MINOR),
    (150, 100, IssueSeverity.MINOR),
    (151, 100, IssueSeverity.MATERIAL),
    (87, 100, None),
    (86, 100, IssueSeverity.MINOR),
    (67, 100, IssueSeverity.MINOR),
    (66, 100, IssueSeverity.MATERIAL),
    (100, 0, IssueSeverity.MATERIAL),
    (100, -1, IssueSeverity.MATERIAL),
    (0, 100, IssueSeverity.MATERIAL),
    (0, 0, None),
    (True, 100, None),
    (100, True, None),
    ("151", 100, None),
])
def test_amount_thresholds(declared, estimate, severity):
    result = audit(evidence("ev-form-declared-amount", amount_eur=declared),
                   evidence("ev-pdf-estimate-amount", amount_eur=estimate))
    if severity is None:
        assert result.status == ConsistencyStatus.CONSISTENT and result.issues == []
        return
    assert result.status == (ConsistencyStatus.INCONSISTENT if severity == IssueSeverity.MATERIAL
                             else ConsistencyStatus.AMBIGUOUS)
    issue, = result.issues
    assert issue.severity == severity
    assert issue.evidence_ids == ["ev-form-declared-amount", "ev-pdf-estimate-amount"]
    assert f"{declared} EUR" in issue.description and f"{estimate} EUR" in issue.description
    assert "ratio" in issue.description


@pytest.mark.parametrize("field, key, values", [
    ("amount", "amount_eur", (1850, 1900, 1800)),
    ("date", "estimate_date", ("2026-11-16", "2026-11-18", "2026-11-19")),
])
def test_conflicting_values_within_and_across_documents(field, key, values):
    base = f"ev-pdf-estimate-{field}"
    ids = [base, f"{base}-v2", f"{base}-d2-v2"]
    result = audit(*(evidence(eid, **{key: value}) for eid, value in zip(ids, values, strict=True)))
    assert result.status == ConsistencyStatus.INCONSISTENT
    issue, = result.issues
    assert issue.evidence_ids == ids
    assert issue.severity == IssueSeverity.MATERIAL
    assert all(str(value) in issue.description for value in values)

    repeated = audit(*(evidence(eid, **{key: values[0]}) for eid in ids))
    assert repeated.status == ConsistencyStatus.CONSISTENT


@pytest.mark.parametrize("incident_type, zone, expected_material", [
    ("mechanical_failure", "aile avant gauche", True),
    ("mechanical_failure", "portière droite", True),
    ("mechanical_failure", "pare-chocs arrière", True),
    ("mechanical_failure", "left side", True),
    ("mechanical_failure", "right fender", True),
    ("mechanical_failure", "gearbox", False),
    ("collision", "front bumper", False),
])
def test_incident_type_and_exterior_panels(incident_type, zone, expected_material):
    result = audit(evidence("ev-form-incident-type", incident_type=incident_type),
                   evidence("ev-pdf-estimate-zones-d2-v2", zones=[zone]))
    if expected_material:
        issue, = result.issues
        assert result.status == ConsistencyStatus.INCONSISTENT
        assert issue.severity == IssueSeverity.MATERIAL
        assert issue.evidence_ids == ["ev-form-incident-type", "ev-pdf-estimate-zones-d2-v2"]
    else:
        assert result.status == ConsistencyStatus.CONSISTENT and result.issues == []


@pytest.mark.parametrize("stated, registry, mismatch", [(300, 500, True), (300, 300.0, False), (True, 300, False),
                                                      (300, False, False)])
def test_deductible(stated, registry, mismatch):
    result = audit(evidence("ev-form-policy-deductible", deductible_eur=stated),
                   evidence("ev-policy-deductible", deductible_eur=registry))
    if mismatch:
        issue, = result.issues
        assert result.status == ConsistencyStatus.AMBIGUOUS
        assert issue.severity == IssueSeverity.MINOR
        assert issue.evidence_ids == ["ev-form-policy-deductible", "ev-policy-deductible"]
        assert "300 EUR" in issue.description and "500 EUR" in issue.description
    else:
        assert result.status == ConsistencyStatus.CONSISTENT and result.issues == []


@pytest.mark.parametrize("evidence_id, status", [
    ("ev-form-missing-description", "missing"),
    ("ev-pdf-estimate-date", "extraction_failed"),
    ("ev-pdf-estimate-date", "low_quality"),
])
def test_missing_failed_or_low_quality_yields_ambiguity(evidence_id, status):
    result = audit(evidence(evidence_id, status=status))
    issue, = result.issues
    assert result.status == ConsistencyStatus.AMBIGUOUS
    assert issue.severity == IssueSeverity.MINOR
    assert issue.evidence_ids == [evidence_id]


@pytest.mark.parametrize("quality, status", [("low_quality", ConsistencyStatus.INCONSISTENT),
                                            ("extraction_failed", ConsistencyStatus.AMBIGUOUS),
                                            ("skipped", ConsistencyStatus.CONSISTENT)])
def test_only_usable_evidence_can_establish_a_conflict(quality, status):
    result = audit(evidence("ev-form-incident-date", incident_date="2026-11-17"),
                   evidence("ev-pdf-estimate-date", estimate_date="2026-11-16", status=quality))
    assert result.status == status


@pytest.mark.parametrize("target, image", [
    (evidence("ev-form-description", description="Front impact at low speed."),
     evidence("ev-image-front-bumper-clear")),
    (evidence("ev-pdf-estimate-zones", zones=["pare-chocs avant"]),
     evidence("ev-image-view-1", damaged=False, view="front", zone="bumper")),
    (evidence("ev-pdf-estimate-zones-d2", zones=["porte gauche"]),
     evidence("ev-image-view-2", damaged=False, zones=["right side", "left door"])),
])
def test_clear_photo_of_same_zone_is_material(target, image):
    result = audit(target, image)
    issue, = result.issues
    assert result.status == ConsistencyStatus.INCONSISTENT
    assert issue.severity == IssueSeverity.MATERIAL
    assert issue.evidence_ids == [target.evidence_id, image.evidence_id]


@pytest.mark.parametrize("zone, opposing_id, corroborating_id", [
    ("front bumper", "ev-image-rear-damage", "ev-image-front-bumper-damage"),
    ("left door", "ev-image-right-side-damage", "ev-image-left-side-damage"),
])
def test_opposite_damage_requires_no_corroborating_photo(zone, opposing_id, corroborating_id):
    estimate = evidence("ev-pdf-estimate-zones", zones=[zone])
    opposite = evidence(opposing_id)
    result = audit(estimate, opposite)
    issue, = result.issues
    assert result.status == ConsistencyStatus.INCONSISTENT
    assert issue.severity == IssueSeverity.MATERIAL
    assert issue.evidence_ids == [estimate.evidence_id, opposing_id]

    supported = audit(estimate, opposite, evidence(corroborating_id))
    assert supported.status == ConsistencyStatus.CONSISTENT and supported.issues == []


@pytest.mark.parametrize("image_id", ["ev-image-front-clear", "ev-image-right-side-clear"])
def test_clear_photo_of_an_unrelated_view_is_minor(image_id):
    estimate = evidence("ev-pdf-estimate-zones", zones=["left front door"])
    result = audit(estimate, evidence(image_id))
    issue, = result.issues
    assert result.status == ConsistencyStatus.AMBIGUOUS
    assert issue.severity == IssueSeverity.MINOR
    assert issue.evidence_ids == [estimate.evidence_id, image_id]
    assert "inadequate visual corroboration" in issue.description.lower()


def test_unrelated_damage_and_unusable_or_non_image_facts_do_not_establish_conflicts():
    estimate = evidence("ev-pdf-estimate-zones", zones=["left door"])
    result = audit(estimate, evidence("ev-image-front-bumper-damage"),
                   evidence("ev-image-left-door-clear", source="form"),
                   evidence("ev-image-left-side-clear", status="skipped"))
    assert result.status == ConsistencyStatus.CONSISTENT and result.issues == []


def test_apply_consistency_creates_a_validated_copy():
    store = EvidenceStore.model_validate(assemble_store_dict("CLM-TEST", [
        evidence("ev-form-missing-description", status="missing"),
    ]))
    result = audit_consistency(store)
    updated = apply_consistency(store, result)
    assert updated is not store
    assert updated.evidences == store.evidences and updated.fraud == store.fraud
    assert updated.consistency == result.to_store() != store.consistency
    assert is_provisional(store)
    assert validate_evidence_store(updated) == updated
