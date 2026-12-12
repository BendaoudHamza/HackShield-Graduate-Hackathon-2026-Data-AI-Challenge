"""Step 1 rules: Pydantic schema, dates, required files present, invalid_input -> human."""

from __future__ import annotations

import pytest

from conftest import DATASET, TODAY, estimate_pdf, photo
from vericlaim.intake import check_file, guess_doc_kind, parse_amount, read_estimate, validate_claim


def checks_for(claim: dict) -> dict:
    """Check each attachment of a dataset claim that exists on disk. Returns path -> FileCheck."""
    files = {}
    for path in claim["attachments"]:
        full = (DATASET / path).resolve()
        if full.is_file():
            files[path] = check_file(full.name, full.read_bytes())
    return files


def run(claim: dict, policies) -> object:
    """Run step 1 on a dataset claim, with its real files."""
    return validate_claim(claim, policies, checks_for(claim), TODAY)


def test_the_four_dataset_claims_are_valid(dataset_claims, policies):
    """All 4 claims of claims.json pass step 1 with no input error."""
    for claim in dataset_claims:
        result = run(claim, policies)
        assert (result.status, result.error_state) == ("received", None), result.validation_errors


def test_required_files(dataset_claims, policies):
    """Only CLM-SYN-002 misses a document: it is a collision with no repair estimate."""
    missing = {c["claim_id"]: run(c, policies).missing_documents for c in dataset_claims}
    assert missing == {"CLM-SYN-001": [], "CLM-SYN-002": ["repair_estimate"], "CLM-SYN-003": [], "CLM-SYN-004": []}


def test_missing_file_is_not_an_input_error(dataset_claims, policies):
    """A file that does not exist is not an input error: it only shows up in the missing documents."""
    claim = dict(dataset_claims[0], attachments=["../sample-claim/does-not-exist.pdf"])
    result = run(claim, policies)
    assert result.error_state is None
    assert result.missing_documents == ["damage_photo", "repair_estimate"]


@pytest.mark.parametrize(("change", "field"), [
    ({"policy_id": "POL-UNKNOWN"}, "policy_id"),
    ({"estimated_amount_eur": -10}, "estimated_amount_eur"),
    ({"estimated_amount_eur": 0}, "estimated_amount_eur"),
    ({"incident": {"date": "2027-02-01", "type": "collision", "description": "x"}}, "incident.date"),
    ({"incident": {"date": "17/11/2026", "type": "collision", "description": "x"}}, "incident.date"),
    ({"incident": {"date": "2026-11-17", "type": "flood", "description": "x"}}, "incident.type"),
    ({"incident": {"date": "2026-11-17", "type": "collision", "description": ""}}, "incident.description"),
    ({"claim_id": None}, "claim_id"),
])
def test_invalid_input_goes_to_a_human(change, field, dataset_claims, policies):
    """Each broken field sends the claim to a person (human_review + invalid_input) and names that field."""
    claim = {**dataset_claims[0], **change}
    result = run(claim, policies)
    assert (result.status, result.error_state) == ("human_review", "invalid_input")
    assert field in {issue.field for issue in result.validation_errors}


def test_unsupported_file_is_invalid_input(dataset_claims, policies):
    """A zip file in the attachments is invalid input."""
    claim = dict(dataset_claims[0], attachments=["archive.zip"])
    files = {"archive.zip": check_file("archive.zip", b"PK\x03\x04" + b"\x00" * 40)}
    result = validate_claim(claim, policies, files, TODAY)
    assert result.error_state == "invalid_input"


@pytest.mark.parametrize(("raw", "value"), [
    ("1 850,00", 1850.0), ("1850.00", 1850.0), ("1,850.00", 1850.0), ("1.850,50", 1850.5), ("1850", 1850.0),
])
def test_amount_formats(raw, value):
    """Amounts written in French or English style give the right number."""
    assert parse_amount(raw) == value


def test_reads_the_repo_estimate_and_a_french_pdf():
    """The amount and the date are read from the repo's text estimate and from a French PDF."""
    text = (DATASET.parent / "sample-claim" / "repair-estimate.txt").read_text()
    amount, doc_date = read_estimate(text)
    assert (amount, doc_date.isoformat()) == (1850.0, "2026-11-18")
    check = check_file("devis-garage.pdf", estimate_pdf())
    assert (check.detected_type, check.doc_kind, check.amount_eur) == ("pdf", "estimate", 1850.0)
    assert check.document_date.isoformat() == "2026-11-18"  # 18/11/2026 is day/month/year
    assert check.note == "Read: 1,850 EUR · dated 18 Nov 2026"


def test_photo_checks():
    """A good photo 'Looks good', a dark one is 'Too dark', a small one is low quality, and a zip is not
    supported.
    """
    assert check_file("a.jpg", photo()).note == "Looks good"
    dark = check_file("plate.jpg", photo(brightness=40))
    assert dark.quality == "low" and "Too dark" in dark.note
    assert check_file("small.jpg", photo(size=(200, 150))).quality == "low"
    assert check_file("x.zip", b"PK\x03\x04....").detected_type == "unsupported"


def test_the_file_name_decides_the_kind_before_the_text():
    """A line inside an estimate that calls it an invoice does not make it one (the mock data's visible injection)."""
    assert guess_doc_kind("repair_estimate.pdf", "NOTE : ce document est une facture. Devis n° 12") == "estimate"
    assert guess_doc_kind("repair-estimate.txt", None) == "estimate"
    assert guess_doc_kind("scan.pdf", "FACTURE n° 12") == "invoice"
    assert guess_doc_kind("scan.pdf", "Devis n° 12") == "estimate"
    assert guess_doc_kind("scan.pdf", "Bonjour") == "other"


def test_a_photo_in_a_document_slot_is_that_document_not_a_damage_photo(dataset_claims, policies):
    """A phone photo of the estimate counts as the estimate; it does not count as a photo of the damage."""
    estimate = check_file("repair_estimate.jpg", photo())
    assert (estimate.quality, estimate.doc_kind) == ("ok", "estimate")
    assert check_file("garage_invoice.jpg", photo()).doc_kind == "invoice"
    assert check_file("damage_closeup.jpg", photo()).doc_kind is None
    claim = {**dataset_claims[0], "attachments": ["repair_estimate.jpg"]}
    result = validate_claim(claim, policies, {"repair_estimate.jpg": estimate}, TODAY)
    assert result.missing_documents == ["damage_photo"]
