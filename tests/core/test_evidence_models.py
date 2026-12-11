import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from backend.evidence.models import ArbiterInput, EvidenceStore
from backend.evidence.validators import validate_against_official_schema


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_STORE = PROJECT_ROOT / "data" / "sample-claim" / "expected-evidence-store.json"


def load_sample_store() -> dict:
    return json.loads(SAMPLE_STORE.read_text(encoding="utf-8"))


def test_official_sample_is_valid_pydantic_and_json_schema() -> None:
    store = EvidenceStore.model_validate(load_sample_store())

    validate_against_official_schema(store)

    assert store.claim_id == "CLM-DEMO-001"
    assert len(store.evidences) == 6


def test_duplicate_evidence_ids_are_rejected() -> None:
    payload = load_sample_store()
    payload["evidences"].append(payload["evidences"][0].copy())

    with pytest.raises(ValidationError, match="must be unique"):
        EvidenceStore.model_validate(payload)


def test_invalid_confidence_is_rejected() -> None:
    payload = load_sample_store()
    payload["evidences"][0]["confidence"] = 1.01

    with pytest.raises(ValidationError):
        EvidenceStore.model_validate(payload)


def test_blind_arbiter_input_rejects_raw_attachments() -> None:
    store = EvidenceStore.model_validate(load_sample_store())

    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        ArbiterInput.model_validate(
            {"evidence_store": store, "attachments": ["raw-document.pdf"]}
        )


def test_official_serialization_keeps_all_required_top_level_fields() -> None:
    payload = EvidenceStore.model_validate(load_sample_store()).to_official_dict()
    assert {"claim_id", "domain", "evidences", "fraud", "consistency"} <= payload.keys()
    assert {"score", "signals"} <= payload["fraud"].keys()
    assert {"status", "issues"} <= payload["consistency"].keys()
