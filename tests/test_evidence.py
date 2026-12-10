import json
from pathlib import Path

import jsonschema
import pytest
from pydantic import ValidationError

from vericlaim.contracts.evidence import (
    ConsistencyReport,
    ConsistencyStatus,
    Evidence,
    EvidenceStore,
    FraudSummary,
    SourceType,
    is_valid_evidence_id,
)


def _schema(repo_root: Path) -> dict:
    return json.loads(
        (repo_root / "contracts" / "evidence-store.schema.json").read_text(
            encoding="utf-8"
        )
    )


def _minimal_store(evidences: list[dict] | None = None) -> EvidenceStore:
    return EvidenceStore.model_validate(
        {
            "claim_id": "CLM-TEST-001",
            "domain": "auto",
            "evidences": evidences or [],
            "fraud": {"score": 0.12, "signals": ["no temporal inconsistency detected"]},
            "consistency": {"status": "consistent", "issues": []},
        }
    )


def test_expected_store_loads_and_validates(repo_root, sample_claim_dir):
    payload = json.loads(
        (sample_claim_dir / "expected-evidence-store.json").read_text(encoding="utf-8")
    )

    store = EvidenceStore.model_validate(payload)

    assert store.claim_id == "CLM-DEMO-001"
    assert store.evidence_ids() == {
        "ev-form-incident-date",
        "ev-pdf-estimate-amount",
        "ev-image-left-side-damage",
        "ev-image-front-bumper-clear",
        "ev-image-rear-view-clear",
        "ev-policy-collision-coverage",
    }
    jsonschema.validate(store.model_dump(mode="json"), _schema(repo_root))


def test_dump_roundtrip_conforms_to_repo_schema(repo_root):
    store = _minimal_store(
        [
            {
                "evidence_id": "ev-form-incident-date",
                "source_type": "form",
                "source_ref": "claim.json#/incident/date",
                "claim": "La date du sinistre declaree est le 2026-11-17.",
                "confidence": 1.0,
                "attributes": {"incident_date": "2026-11-17"},
            }
        ]
    )

    dumped = store.model_dump(mode="json")
    jsonschema.validate(dumped, _schema(repo_root))

    reloaded = EvidenceStore.model_validate(dumped)
    assert reloaded == store


def test_duplicate_evidence_ids_are_rejected():
    duplicate = {
        "evidence_id": "ev-form-incident-date",
        "source_type": "form",
        "claim": "duplicate",
        "confidence": 1.0,
    }

    with pytest.raises(ValidationError):
        _minimal_store([duplicate, duplicate])


def test_evidence_id_pattern_is_enforced():
    with pytest.raises(ValidationError):
        Evidence(
            evidence_id="EVIDENCE-1",
            source_type=SourceType.FORM,
            claim="invalid identifier",
            confidence=1.0,
        )

    assert is_valid_evidence_id("ev-form-incident-date")
    assert not is_valid_evidence_id("ev-Form-Incident")


def test_confidence_bounds_are_enforced():
    for invalid in (-0.01, 1.01):
        with pytest.raises(ValidationError):
            Evidence(
                evidence_id="ev-form-incident-date",
                source_type=SourceType.FORM,
                claim="out of bounds",
                confidence=invalid,
            )


def test_empty_claim_text_is_rejected():
    with pytest.raises(ValidationError):
        Evidence(
            evidence_id="ev-form-incident-date",
            source_type=SourceType.FORM,
            claim="",
            confidence=1.0,
        )


def test_unknown_source_type_is_rejected():
    with pytest.raises(ValidationError):
        Evidence(
            evidence_id="ev-form-incident-date",
            source_type="sensor",
            claim="unsupported source",
            confidence=1.0,
        )


def test_domain_is_restricted_to_auto():
    with pytest.raises(ValidationError):
        EvidenceStore(claim_id="CLM-TEST-001", domain="home")


def test_with_evidence_revalidates_and_extends():
    store = _minimal_store()
    entry = Evidence(
        evidence_id="ev-form-incident-date",
        source_type=SourceType.FORM,
        claim="La date du sinistre declaree est le 2026-11-17.",
        confidence=1.0,
    )

    extended = store.with_evidence(entry)

    assert store.evidences == []
    assert extended.evidence_ids() == {"ev-form-incident-date"}
    assert extended.get("ev-form-incident-date") == entry
    assert extended.get("ev-absent") is None


def test_fraud_summary_bounds():
    with pytest.raises(ValidationError):
        FraudSummary(score=1.5)

    assert FraudSummary(score=0.0).signals == []


def test_consistency_defaults_to_consistent():
    report = ConsistencyReport()

    assert report.status is ConsistencyStatus.CONSISTENT
    assert report.issues == []
