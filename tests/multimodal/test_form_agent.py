from __future__ import annotations

import copy

from backend.multimodal.contracts import validate_against_official_schema

from .conftest import ev, run_form


def codes(report):
    return {e.code for e in report.result.errors}


def test_sample_format(sample_form):
    r = run_form(sample_form, ref="claim.json")
    assert r.result.status == "success"
    assert ev(r, "ev-form-incident-date").attributes["incident_date"] == "2026-11-17"
    assert ev(r, "ev-form-incident-date").source_ref == "claim.json#/incident/date"
    assert ev(r, "ev-form-declared-amount").attributes["amount_eur"] == 1850
    pol = ev(r, "ev-form-policy-reference").attributes
    assert pol["policy_id"] == "POL-SYN-001" and pol["declared_deductible_eur"] == 300
    att = ev(r, "ev-form-attachments").attributes
    assert att["image_count"] == 3 and att["repair_document_count"] == 1
    # no incident type in this format: reported as a warning, never inferred
    assert ev(r, "ev-form-incident-type") is None
    assert r.artifacts["warnings"]
    assert all(e.attributes["source_id"] == "form-CLM-DEMO-001" for e in r.result.evidences)


def test_synthetic_format_all_cases(synthetic_forms):
    for form in synthetic_forms:
        r = run_form(form)
        assert r.result.status == "success", (form["claim_id"], r.result.errors)
        assert ev(r, "ev-form-incident-type").attributes["incident_type"] == form["incident"]["type"]
        assert ev(r, "ev-form-declared-amount").attributes["amount_eur"] == form["estimated_amount_eur"]
        assert ev(r, "ev-form-description").attributes["incident_description"] == form["incident"]["description"]
        assert ev(r, "ev-form-reported-by").attributes["reported_by"] == "policyholder"
        for e in r.result.evidences:
            validate_against_official_schema(e)


def test_unknown_incident_type_maps_to_other(synthetic_forms):
    form = copy.deepcopy(synthetic_forms[0])
    form["incident"]["type"] = "meteorite"
    a = ev(run_form(form), "ev-form-incident-type").attributes
    assert a["incident_type"] == "other" and a["incident_type_raw"] == "meteorite"


def test_attachment_inventory_counts_real_kinds(synthetic_forms):
    no_doc = next(f for f in synthetic_forms if len(f["attachments"]) == 1 and f["attachments"][0].endswith(".svg"))
    att = ev(run_form(no_doc), "ev-form-attachments").attributes
    assert att["repair_document_count"] == 0 and att["image_count"] == 1


def test_missing_and_invalid_fields(synthetic_forms):
    form = copy.deepcopy(synthetic_forms[0])
    del form["incident"]["date"]
    form["estimated_amount_eur"] = "not a number"
    form["attachments"] = "oops"
    r = run_form(form)
    assert r.result.status == "partial"
    assert ev(r, "ev-form-incident-date") is None
    assert ev(r, "ev-form-declared-amount") is None
    assert codes(r) == {"invalid_input"} and len(r.result.errors) == 3


def test_negative_amount_and_alt_date_format(synthetic_forms):
    form = copy.deepcopy(synthetic_forms[0])
    form["incident"]["date"] = "17/11/2026"
    form["estimated_amount_eur"] = -5
    r = run_form(form)
    assert ev(r, "ev-form-incident-date").attributes["incident_date"] == "2026-11-17"
    assert ev(r, "ev-form-declared-amount") is None


def test_empty_form_is_failure():
    r = run_form({}, claim_id="X")
    assert r.result.status == "failure" and codes(r) == {"invalid_input"} and not r.result.evidences


def test_claim_id_mismatch_is_flagged(synthetic_forms):
    r = run_form(synthetic_forms[0], claim_id="CLM-OTHER")
    assert any("claim_id" in e.message for e in r.result.errors)
