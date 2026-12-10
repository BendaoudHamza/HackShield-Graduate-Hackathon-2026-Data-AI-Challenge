"""Tests for the cross-document consistency audit."""

import json

import pytest

from vericlaim.agents.consistency import (
    AuditSeverity,
    apply_audit,
    audit_amounts,
    audit_dates,
    audit_store,
    audit_zones,
)
from vericlaim.agents.documents import process_estimate
from vericlaim.agents.form_agent import process_form
from vericlaim.agents.image_agent_svg import process_vector_image
from vericlaim.agents.zones import zones_in_text
from vericlaim.contracts.claim import AttachmentKind, ClaimFolder
from vericlaim.contracts.evidence import Evidence, EvidenceStore
from vericlaim.ingest.loader import load_claim_folder, parse_claim_form, resolve_attachment
from vericlaim.ingest.policy import PolicyBook


def _build_store(folder: ClaimFolder) -> EvidenceStore:
    taken: set[str] = set()
    evidences = list(process_form(folder, taken).evidence)
    for attachment in folder.attachments:
        if attachment.kind is AttachmentKind.IMAGE:
            evidences.extend(process_vector_image(attachment, taken).evidence)
        elif attachment.kind in (AttachmentKind.DOCUMENT, AttachmentKind.PDF):
            evidences.extend(process_estimate(attachment, taken).evidence)
    return EvidenceStore(claim_id=folder.form.claim_id, evidences=evidences)


def _synthetic_folder(synthetic_dir, claim_id: str) -> ClaimFolder:
    payload = json.loads(
        (synthetic_dir / "claims.json").read_text(encoding="utf-8")
    )
    claim = next(item for item in payload if item["claim_id"] == claim_id)
    form = parse_claim_form(claim)
    book = PolicyBook.from_json(synthetic_dir / "policies.json")
    attachments = [
        resolve_attachment(synthetic_dir, ref.path, ref.type)
        for ref in form.attachments
    ]
    return ClaimFolder(
        root=synthetic_dir,
        form=form,
        attachments=attachments,
        policy=book.get(form.effective_policy_id),
    )


def _evidence(
    evidence_id: str,
    attributes: dict,
    source_type: str = "form",
) -> Evidence:
    return Evidence(
        evidence_id=evidence_id,
        source_type=source_type,
        claim="test evidence",
        confidence=1.0,
        attributes=attributes,
    )


def _store(*entries: Evidence) -> EvidenceStore:
    return EvidenceStore(claim_id="CLM-TEST-001", evidences=list(entries))


def test_sample_claim_is_consistent(sample_claim_dir):
    store = _build_store(load_claim_folder(sample_claim_dir))

    report = audit_store(store)

    assert report.findings == []
    assert report.status.value == "consistent"


def test_synthetic_001_is_consistent(synthetic_dir):
    report = audit_store(_build_store(_synthetic_folder(synthetic_dir, "CLM-SYN-001")))

    assert report.findings == []


def test_synthetic_002_missing_estimate_is_ambiguous(synthetic_dir):
    report = audit_store(_build_store(_synthetic_folder(synthetic_dir, "CLM-SYN-002")))

    assert report.codes == {"missing_repair_estimate"}
    assert report.status.value == "ambiguous"


def test_synthetic_003_flags_amount_and_timing_contradictions(synthetic_dir):
    report = audit_store(_build_store(_synthetic_folder(synthetic_dir, "CLM-SYN-003")))

    assert "amount_mismatch" in report.codes
    assert "estimate_before_incident" in report.codes
    assert report.status.value == "inconsistent"


def test_synthetic_004_contradictions_are_reported_but_route_is_coverage_first(
    synthetic_dir,
):
    report = audit_store(_build_store(_synthetic_folder(synthetic_dir, "CLM-SYN-004")))

    # The estimate shipped with the dataset is reused and again predates the
    # declared incident; the audit reports it factually. Routing for an excluded
    # incident type is decided by coverage, before inconsistency gating.
    assert "amount_mismatch" in report.codes
    assert report.status.value == "inconsistent"


def test_estimate_before_incident_is_critical():
    store = _store(
        _evidence("ev-form-incident-date", {"incident_date": "2026-11-25"}),
        _evidence("ev-pdf-estimate-date", {"date": "2026-11-18"}, "pdf"),
    )

    findings = audit_dates(store)

    assert [finding.code for finding in findings] == ["estimate_before_incident"]
    assert findings[0].severity is AuditSeverity.CRITICAL


def test_incident_outside_policy_window_is_critical():
    store = _store(
        _evidence("ev-form-incident-date", {"incident_date": "2027-01-05"}),
        _evidence(
            "ev-policy-effective-dates",
            {"effective_from": "2026-01-01", "effective_to": "2026-12-31"},
            "contract",
        ),
    )

    findings = audit_dates(store)

    assert [finding.code for finding in findings] == [
        "incident_outside_policy_window"
    ]


def test_amount_mismatch_threshold():
    within = _store(
        _evidence("ev-form-estimated-amount", {"amount_eur": 1850}),
        _evidence("ev-pdf-estimate-amount", {"amount_eur": 1600}, "pdf"),
    )
    beyond = _store(
        _evidence("ev-form-estimated-amount", {"amount_eur": 1850}),
        _evidence("ev-pdf-estimate-amount", {"amount_eur": 1200}, "pdf"),
    )

    assert audit_amounts(within) == []
    assert [finding.code for finding in audit_amounts(beyond)] == ["amount_mismatch"]


def test_estimate_zone_mismatch_is_critical():
    store = _store(
        _evidence("ev-pdf-estimate-zone", {"zone": "pare-chocs avant"}, "pdf"),
        _evidence(
            "ev-image-side-front-left-door",
            {"view": "side", "zone": "front_left_door", "severity": "moderate"},
            "image",
        ),
    )

    findings = audit_zones(store)

    assert [finding.code for finding in findings] == ["zone_mismatch_estimate"]
    assert findings[0].severity is AuditSeverity.CRITICAL


def test_description_zone_mismatch_is_a_warning():
    store = _store(
        _evidence(
            "ev-form-incident-description",
            {"description": "Choc sur le pare-chocs avant"},
        ),
        _evidence(
            "ev-image-side-front-left-door",
            {"view": "side", "zone": "front_left_door", "severity": "moderate"},
            "image",
        ),
    )

    findings = audit_zones(store)

    assert [finding.code for finding in findings] == ["zone_mismatch_description"]
    assert findings[0].severity is AuditSeverity.WARNING


def test_multi_zone_descriptions_are_all_extracted():
    zones = zones_in_text("aile avant gauche et portiere avant gauche")

    assert zones == {"front_left_fender", "front_left_door"}


def test_apply_audit_updates_the_store_consistency_section():
    store = _store(
        _evidence("ev-form-incident-date", {"incident_date": "2026-11-25"}),
        _evidence("ev-pdf-estimate-date", {"date": "2026-11-18"}, "pdf"),
    )
    report = audit_store(store)

    applied = apply_audit(store, report)

    assert applied.consistency.status.value == "inconsistent"
    assert applied.consistency.issues == [finding.message for finding in report.findings]
    assert store.consistency.status.value == "consistent"  # original untouched
