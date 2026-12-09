"""Tests for EvidenceStore JSON schema compliance and dual-format claim ingestion."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from vericlaim.config import get_settings
from vericlaim.ingestion import (
    InvalidClaimInputError,
    load_claim_file,
    load_synthetic_dataset,
    normalize_claim_payload,
)
from vericlaim.schemas import (
    EvidenceItem,
    EvidenceStore,
    SourceType,
    validate_against_contract_schema,
)


def test_expected_demo_evidence_store_matches_contract_schema() -> None:
    settings = get_settings()
    expected_path = settings.sample_claim_path.parent / "expected-evidence-store.json"
    raw = json.loads(expected_path.read_text(encoding="utf-8"))
    store = EvidenceStore.model_validate(raw)
    validate_against_contract_schema(store, settings.schema_path)
    assert store.claim_id == "CLM-DEMO-001"
    assert len(store.evidences) == 6


def test_invalid_evidence_id_pattern_is_rejected() -> None:
    with pytest.raises(ValidationError):
        EvidenceItem(
            evidence_id="EV_BAD_ID",
            source_type=SourceType.FORM,
            claim="Invalid ID test",
            confidence=1.0,
        )


def test_load_sample_and_synthetic_claims_unifies_both_schemas() -> None:
    settings = get_settings()
    demo = load_claim_file(settings.sample_claim_path, settings)
    assert demo.claim_id == "CLM-DEMO-001"
    assert demo.policy is not None
    assert "collision_damage" in demo.policy.coverage
    assert len(demo.attachments) == 4

    synthetic = load_synthetic_dataset(settings.synthetic_dir)
    assert [c.claim_id for c in synthetic] == [
        "CLM-SYN-001",
        "CLM-SYN-002",
        "CLM-SYN-003",
        "CLM-SYN-004",
    ]
    assert all(c.policy is not None for c in synthetic)


def test_non_auto_domain_and_unsupported_extension_raise_invalid_input(tmp_path: Path) -> None:
    with pytest.raises(InvalidClaimInputError):
        normalize_claim_payload(
            {
                "claim_id": "CLM-BAD-DOMAIN",
                "domain": "habitation",
                "estimated_amount_eur": 500,
                "incident": {"date": "2026-10-01", "type": "fire", "description": "Kitchen"},
                "policy": {"policy_id": "POL-1", "coverage": ["fire"], "deductible_eur": 100},
                "attachments": [],
            },
            base_dir=tmp_path,
        )

    bad_exe = tmp_path / "payload.exe"
    bad_exe.write_bytes(b"MZ")
    with pytest.raises(InvalidClaimInputError):
        normalize_claim_payload(
            {
                "claim_id": "CLM-BAD-EXT",
                "domain": "auto",
                "estimated_amount_eur": 500,
                "incident": {"date": "2026-10-01", "type": "collision", "description": "Bumper"},
                "policy": {
                    "policy_id": "POL-1",
                    "coverage": ["collision_damage"],
                    "deductible_eur": 100,
                },
                "attachments": ["payload.exe"],
            },
            base_dir=tmp_path,
        )
