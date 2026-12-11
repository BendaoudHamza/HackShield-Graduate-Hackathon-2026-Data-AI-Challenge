from pathlib import Path

import pytest

from app.agents.form_agent import extract_form_evidence
from app.ingestion.loader import load_claim, load_claims
from app.ingestion.pipeline import ingest_claim
from app.schemas.claim import Claim
from app.schemas.evidence import Evidence

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = REPOSITORY_ROOT / "data"


def _claim(**overrides: object) -> Claim:
    values: dict[str, object] = {
        "claim_id": "CLM-TEST-001",
        "policy_id": "POL-TEST-001",
        "incident": {
            "date": "2026-11-17",
            "type": "collision",
            "description": "Lateral impact while parking.",
            "location": "Zone A",
        },
        "estimated_amount_eur": 1850,
        "attachments": [],
    }
    values.update(overrides)
    return Claim.model_validate(values)


def test_extracts_declared_claim_fields_as_form_evidence() -> None:
    evidence = extract_form_evidence(_claim())

    assert [item.evidence_id for item in evidence] == [
        "ev-form-incident-date",
        "ev-form-incident-type",
        "ev-form-incident-description",
        "ev-form-incident-location",
        "ev-form-estimated-amount",
        "ev-form-policy-id",
    ]
    by_id = {item.evidence_id: item for item in evidence}
    assert all(isinstance(item, Evidence) for item in evidence)
    assert all(item.source_type == "form" and item.confidence == 1.0 for item in evidence)
    assert by_id["ev-form-incident-date"].source_ref == "claim:CLM-TEST-001#/incident/date"
    assert by_id["ev-form-incident-date"].attributes == {"incident_date": "2026-11-17"}
    assert by_id["ev-form-incident-type"].attributes == {"incident_type": "collision"}
    assert by_id["ev-form-incident-description"].attributes == {
        "incident_description": "Lateral impact while parking."
    }
    assert by_id["ev-form-incident-location"].attributes == {"incident_location": "Zone A"}
    assert by_id["ev-form-estimated-amount"].claim == (
        "The claimant declares an estimated damage amount of 1850 EUR."
    )
    assert by_id["ev-form-estimated-amount"].attributes == {
        "amount_eur": 1850.0,
        "currency": "EUR",
    }
    assert by_id["ev-form-policy-id"].attributes == {"policy_id": "POL-TEST-001"}


def test_extracts_meaningful_optional_metadata_and_demo_policy_declarations() -> None:
    claim = _claim(
        declared_at="2026-11-18T09:30:00Z",
        reported_by="policyholder",
        policy={"policy_id": "POL-TEST-001", "coverage": "collision", "deductible_eur": 300},
    )

    by_id = {item.evidence_id: item for item in extract_form_evidence(claim)}

    assert by_id["ev-form-declared-at"].attributes == {"declared_at": "2026-11-18T09:30:00+00:00"}
    assert by_id["ev-form-reported-by"].attributes == {"reported_by": "policyholder"}
    assert by_id["ev-form-policy-coverage"].source_type == "form"
    assert by_id["ev-form-policy-coverage"].attributes == {"coverage": "collision"}
    assert "declares" in by_id["ev-form-policy-coverage"].claim
    assert by_id["ev-form-policy-deductible"].attributes == {
        "deductible_eur": 300,
        "currency": "EUR",
    }
    assert not any(item.source_type == "contract" for item in by_id.values())


def test_absent_or_blank_optional_fields_do_not_create_evidence() -> None:
    claim = _claim(
        incident={"date": "2026-11-17", "description": "", "type": None, "location": "   "},
        reported_by="   ",
        policy=None,
    )

    ids = [item.evidence_id for item in extract_form_evidence(claim)]

    assert ids == ["ev-form-incident-date", "ev-form-estimated-amount", "ev-form-policy-id"]


@pytest.mark.parametrize("amount", [0, 1e15])
def test_preserves_zero_and_large_amounts(amount: float) -> None:
    result = next(
        item
        for item in extract_form_evidence(_claim(estimated_amount_eur=amount))
        if item.evidence_id.endswith("estimated-amount")
    )
    assert result.attributes["amount_eur"] == amount


def test_preserves_unicode_and_special_characters() -> None:
    description = 'Collision \u00e0 Montr\u00e9al \u2014 "porte gauche" & d\u00e9bris \U0001f697'
    result = next(
        item
        for item in extract_form_evidence(
            _claim(incident={"date": "2026-11-17", "description": description})
        )
        if item.evidence_id == "ev-form-incident-description"
    )
    assert result.attributes["incident_description"] == description
    assert description in result.claim


def test_extraction_is_deterministic_ordered_and_does_not_mutate_input() -> None:
    claim = _claim()
    original = claim.model_dump(mode="json")

    first = extract_form_evidence(claim)
    second = extract_form_evidence(claim)

    assert [item.model_dump(mode="json") for item in first] == [
        item.model_dump(mode="json") for item in second
    ]
    assert len({item.evidence_id for item in first}) == len(first)
    assert claim.model_dump(mode="json") == original
    assert all(Evidence.model_validate(item.model_dump()) == item for item in first)
    assert all(item.model_dump_json() for item in first)


def test_extracts_valid_claim_without_attachments() -> None:
    claim = _claim(attachments=[])
    assert len(extract_form_evidence(claim)) == 6


def test_preserves_declared_amount_without_document_comparison() -> None:
    evidence = next(
        item
        for item in extract_form_evidence(_claim(estimated_amount_eur=9800))
        if item.evidence_id == "ev-form-estimated-amount"
    )
    assert evidence.attributes["amount_eur"] == 9800.0
    assert "9800 EUR" in evidence.claim
    assert "actual" not in evidence.claim.lower()


def test_official_claims_pass_ingestion_and_produce_valid_form_evidence() -> None:
    demo_path = DATA_ROOT / "sample-claim" / "claim.json"
    synthetic_path = DATA_ROOT / "synthetic-dataset" / "claims.json"
    raw_claims = [load_claim(demo_path), *load_claims(synthetic_path)]
    contexts = [demo_path.parent, *([synthetic_path.parent] * 4)]
    expected_ids = [
        "CLM-DEMO-001",
        "CLM-SYN-001",
        "CLM-SYN-002",
        "CLM-SYN-003",
        "CLM-SYN-004",
    ]
    expected_amounts = [1850.0, 1850.0, 4200.0, 9800.0, 3100.0]
    expected_counts = [8, 6, 6, 6, 6]

    for raw, base_dir, expected_id, expected_amount, expected_count in zip(
        raw_claims, contexts, expected_ids, expected_amounts, expected_counts, strict=True
    ):
        result = ingest_claim(raw, base_dir, DATA_ROOT)
        assert result.claim is not None
        assert result.claim.claim_id == expected_id
        assert result.status == "success"
        evidence = extract_form_evidence(result.claim)
        assert len(evidence) == expected_count
        assert all(isinstance(item, Evidence) for item in evidence)
        assert len({item.evidence_id for item in evidence}) == len(evidence)
        amount = next(
            item for item in evidence if item.evidence_id == "ev-form-estimated-amount"
        )
        assert amount.attributes["amount_eur"] == expected_amount
        assert amount.source_ref == f"claim:{expected_id}#/estimated_amount_eur"
        assert all(item.source_ref.startswith(f"claim:{expected_id}#/") for item in evidence)

    synthetic_003 = ingest_claim(raw_claims[3], contexts[3], DATA_ROOT).claim
    assert synthetic_003 is not None
    amount = next(
        item
        for item in extract_form_evidence(synthetic_003)
        if item.evidence_id == "ev-form-estimated-amount"
    )
    assert amount.attributes["amount_eur"] == 9800.0
