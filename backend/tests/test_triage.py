"""Triage: the weak evidence of a claim is listed for the handler, and files are shown in the right group."""

from __future__ import annotations

import pytest

from conftest import needs_postgres, photo
from vericlaim.triage import DocumentFacts, FileFacts, group_of, slot_of, triage

CLEAN = dict(description="Rear-ended at a red light on Bd Zerktouni, the rear bumper is dented.",
             location="Casablanca", claimed=1850.0, missing_documents=[], validation_errors=[], error_state=None,
             files=[FileFacts("uploads/C/damage_closeup.jpg", "photo", "ok", "Looks good")],
             documents=[DocumentFacts("uploads/C/repair_estimate.pdf", "ok", 1850.0, True, "Garage du Centre")])


def codes(**changes):
    return [f.code for f in triage(**{**CLEAN, **changes})]


def test_a_clean_claim_has_nothing_to_look_at():
    assert codes() == []


def test_the_weak_claim_of_the_audit_is_fully_flagged():
    """One-character description, no place, a rejected photo, an empty estimate: every problem is named."""
    flags = triage(**{**CLEAN, "description": "x", "location": "",
                      "files": [FileFacts("uploads/C/number_plate.jpg", "photo", "low",
                                          "We can't see a car in this photo.")],
                      "documents": [DocumentFacts("uploads/C/repair_estimate.jpg", "ok", None, False, None)]})
    assert [f.code for f in flags] == ["description_short", "place_missing", "file_rejected", "document_unreadable",
                                       "amount_not_backed"]
    assert flags[0].message == "Description too short (1 character)"
    assert "number-plate photo" in flags[2].message and "can't see a car" in flags[2].message


def test_a_voice_statement_replaces_the_written_description():
    voice = FileFacts("uploads/C/voice_statement.webm", "audio", "ok", "Voice statement received")
    assert "description_short" not in codes(description="", files=[*CLEAN["files"], voice])


@pytest.mark.parametrize(("claimed", "expected"), [(1850.0, []), (2200.0, []), (9800.0, ["amount_above_estimate"])])
def test_the_amount_is_compared_with_the_estimate(claimed, expected):
    """Up to 20 % above the estimate is backed; 5 times the estimate is not."""
    assert codes(claimed=claimed) == expected


def test_a_total_read_on_arrival_backs_the_amount_before_the_model_ran():
    assert codes(documents=[], checked_totals=[1850.0]) == []
    assert codes(documents=[]) == ["amount_not_backed"]


def test_a_document_with_some_fields_missing_is_a_check_not_a_problem():
    estimate = DocumentFacts("uploads/C/repair_estimate.pdf", "ok", 1850.0, False, None)
    flags = triage(**{**CLEAN, "documents": [estimate]})
    assert [(f.code, f.level) for f in flags] == [("document_fields_missing", "check")]
    assert flags[0].message == "Repair estimate: no date, no issuer found"


def test_step_1_results_are_kept():
    flags = codes(missing_documents=["damage_photo"],
                  validation_errors=[{"field": "policy_id", "message": "Policy X does not exist."}])
    assert flags == ["validation", "missing_document"]


@pytest.mark.parametrize(("path", "detected", "group"), [
    ("uploads/C/repair_estimate.jpg", "photo", "document"),  # a phone photo of the estimate is a document
    ("uploads/C/damage_closeup.jpg", "photo", "photo"),
    ("uploads/C/voice_statement.webm", "audio", "voice"),
    ("data/sample-claim/damage-left-side.svg", "svg", "photo"),  # dataset files have free names
    ("data/sample-claim/repair-estimate.txt", "text", "document"),
])
def test_files_are_grouped_by_the_slot_they_were_sent_in(path, detected, group):
    assert group_of(path, detected) == group


def test_slot_names_are_read_from_the_file_name():
    assert slot_of("uploads/C/garage_invoice.pdf") == "garage_invoice"
    assert slot_of("data/sample-claim/damage-left-side.svg") is None


@needs_postgres
def test_the_api_lists_the_flags_and_puts_a_document_photo_under_documents(client):
    """End to end: a claim with an 'x' description and a photo sent as the estimate."""
    sent = client.post("/claims", data={
        "policy_id": "POL-SYN-AUTO-001", "incident_date": "2026-11-17", "incident_type": "collision",
        "description": "x", "estimated_amount_eur": "1850", "contact_email": "a@example.com",
    }, files={"repair_estimate": ("estimate.jpg", photo(), "image/jpeg")}).json()
    detail = client.get(f"/admin/claims/{sent['claim_id']}").json()
    assert {f["path"].rsplit("/", 1)[-1]: f["group"] for f in detail["files"]} == {"repair_estimate.jpg": "document"}
    flag_codes = [f["code"] for f in detail["attention"]]
    assert {"description_short", "place_missing", "amount_not_backed"} <= set(flag_codes)
    row = next(r for r in client.get("/admin/claims").json() if r["claim_id"] == sent["claim_id"])
    assert [f["code"] for f in row["attention"]] == flag_codes
