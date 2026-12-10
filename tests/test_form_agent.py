"""Tests for claim-form evidence emission."""

import json

from vericlaim.agents.form_agent import process_form
from vericlaim.contracts.claim import ClaimFolder
from vericlaim.ingest.loader import load_claim_folder, parse_claim_form
from vericlaim.ingest.policy import PolicyBook


def test_sample_claim_evidence(sample_claim_dir):
    folder = load_claim_folder(sample_claim_dir)

    result = process_form(folder, set())
    by_id = {entry.evidence_id: entry for entry in result.evidence}

    assert "ev-form-incident-date" in by_id
    assert by_id["ev-form-incident-date"].attributes == {"incident_date": "2026-11-17"}
    assert by_id["ev-form-incident-date"].source_ref == "claim.json#/incident/date"
    assert by_id["ev-form-estimated-amount"].attributes == {"amount_eur": 1850}
    form_evidence = [
        entry
        for entry in result.evidence
        if not entry.evidence_id.startswith("ev-policy-")
    ]
    assert all(entry.source_type.value == "form" for entry in form_evidence)
    assert all(entry.confidence == 1.0 for entry in form_evidence)
    assert by_id["ev-policy-deductible"].attributes == {"deductible_eur": 300}
    assert by_id["ev-policy-deductible"].source_type.value == "contract"


def _synthetic_folder(synthetic_dir, claim_id: str) -> ClaimFolder:
    payload = json.loads(
        (synthetic_dir / "claims.json").read_text(encoding="utf-8")
    )
    claim = next(item for item in payload if item["claim_id"] == claim_id)
    form = parse_claim_form(claim)
    book = PolicyBook.from_json(synthetic_dir / "policies.json")
    return ClaimFolder(
        root=synthetic_dir,
        form=form,
        policy=book.get(form.effective_policy_id),
    )


def test_synthetic_claim_includes_policy_evidence(synthetic_dir):
    folder = _synthetic_folder(synthetic_dir, "CLM-SYN-001")

    result = process_form(folder, set())
    by_id = {entry.evidence_id: entry for entry in result.evidence}

    assert by_id["ev-form-incident-type"].attributes == {"incident_type": "collision"}
    assert by_id["ev-policy-deductible"].attributes == {"deductible_eur": 300}
    assert by_id["ev-policy-coverage"].source_type.value == "contract"
    assert by_id["ev-policy-effective-dates"].attributes == {
        "effective_from": "2026-01-01",
        "effective_to": "2026-12-31",
    }


def test_mechanical_failure_type_is_captured(synthetic_dir):
    folder = _synthetic_folder(synthetic_dir, "CLM-SYN-004")

    result = process_form(folder, set())
    by_id = {entry.evidence_id: entry for entry in result.evidence}

    assert by_id["ev-form-incident-type"].attributes == {
        "incident_type": "mechanical_failure"
    }


def test_missing_amount_emits_no_amount_evidence(tmp_path):
    form = parse_claim_form(
        {"claim_id": "CLM-X", "incident": {"date": "2026-11-17", "description": "x"}}
    )
    folder = ClaimFolder(root=tmp_path, form=form)

    result = process_form(folder, set())
    ids = {entry.evidence_id for entry in result.evidence}

    assert "ev-form-estimated-amount" not in ids


def test_evidence_ids_stay_unique_across_specialists(sample_claim_dir):
    folder = load_claim_folder(sample_claim_dir)
    taken: set[str] = set()

    first = process_form(folder, taken)
    second = process_form(folder, taken)

    first_ids = {entry.evidence_id for entry in first.evidence}
    second_ids = {entry.evidence_id for entry in second.evidence}
    assert first_ids.isdisjoint(second_ids)
    assert "ev-form-incident-date" in first_ids
    assert "ev-form-incident-date-2" in second_ids
