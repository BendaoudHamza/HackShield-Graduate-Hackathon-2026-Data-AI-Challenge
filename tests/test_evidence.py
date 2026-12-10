import pytest
from pydantic import ValidationError

from vericlaim.schemas.evidence import EvidenceStore


def valid_evidence_store():
    return {
        "claim_id": "CLM-DEMO-001",
        "domain": "auto",
        "evidences": [
            {
                "evidence_id": "ev-form-incident-date",
                "source_type": "form",
                "source_ref": "claim.json#/incident/date",
                "claim": "Incident date is 2026-11-17.",
                "confidence": 1.0,
                "attributes": {
                    "incident_date": "2026-11-17"
                },
            }
        ],
        "fraud": {
            "score": 0.12,
            "signals": [],
        },
        "consistency": {
            "status": "consistent",
            "issues": [],
        },
    }


def test_valid_evidence_store():
    store = EvidenceStore.model_validate(
        valid_evidence_store()
    )

    assert store.claim_id == "CLM-DEMO-001"
    assert store.domain == "auto"
    assert len(store.evidences) == 1


def test_confidence_must_be_between_zero_and_one():
    data = valid_evidence_store()
    data["evidences"][0]["confidence"] = 1.5

    with pytest.raises(ValidationError):
        EvidenceStore.model_validate(data)


def test_invalid_evidence_id():
    data = valid_evidence_store()
    data["evidences"][0]["evidence_id"] = "INVALID-ID"

    with pytest.raises(ValidationError):
        EvidenceStore.model_validate(data)


def test_duplicate_evidence_ids():
    data = valid_evidence_store()
    data["evidences"].append(data["evidences"][0].copy())

    with pytest.raises(ValidationError):
        EvidenceStore.model_validate(data)