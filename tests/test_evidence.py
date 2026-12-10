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


# ---------------------------------------------------------------------------
# Hardening tests
# ---------------------------------------------------------------------------
import copy
import json
import math
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def _mutated(mutator):
    data = copy.deepcopy(valid_evidence_store())
    mutator(data)
    return data


def test_official_expected_evidence_store_is_valid():
    path = REPO_ROOT / "data" / "sample-claim" / "expected-evidence-store.json"
    store = EvidenceStore.model_validate(json.loads(path.read_text(encoding="utf-8")))
    assert store.claim_id == "CLM-DEMO-001"
    assert len(store.evidences) == 6


@pytest.mark.parametrize("value", [0, 1, 0.0, 1.0, 0.5])
def test_confidence_boundaries_accepted(value):
    data = _mutated(lambda d: d["evidences"][0].update(confidence=value))
    assert EvidenceStore.model_validate(data).evidences[0].confidence == value


@pytest.mark.parametrize("value", [-0.01, 1.01, True, False, "0.5", None, math.nan, math.inf, -math.inf])
def test_confidence_invalid_values_rejected(value):
    data = _mutated(lambda d: d["evidences"][0].update(confidence=value))
    with pytest.raises(ValidationError):
        EvidenceStore.model_validate(data)


@pytest.mark.parametrize("value", [0, 1, 0.0, 1.0, 0.12])
def test_fraud_score_boundaries_accepted(value):
    data = _mutated(lambda d: d["fraud"].update(score=value))
    assert EvidenceStore.model_validate(data).fraud.score == value


@pytest.mark.parametrize("value", [-0.1, 1.1, True, False, "0.5", None, math.nan, math.inf])
def test_fraud_score_invalid_values_rejected(value):
    data = _mutated(lambda d: d["fraud"].update(score=value))
    with pytest.raises(ValidationError):
        EvidenceStore.model_validate(data)


@pytest.mark.parametrize("value", ["", "   ", "\t\n"])
def test_empty_claim_id_rejected(value):
    data = _mutated(lambda d: d.update(claim_id=value))
    with pytest.raises(ValidationError):
        EvidenceStore.model_validate(data)


@pytest.mark.parametrize("value", ["", "   "])
def test_empty_evidence_claim_rejected(value):
    data = _mutated(lambda d: d["evidences"][0].update(claim=value))
    with pytest.raises(ValidationError):
        EvidenceStore.model_validate(data)


@pytest.mark.parametrize(
    "mutator",
    [
        lambda d: d.update(raw_doc="x"),
        lambda d: d["evidences"][0].update(extra="x"),
        lambda d: d["fraud"].update(extra="x"),
        lambda d: d["consistency"].update(extra="x"),
    ],
)
def test_extra_fields_rejected(mutator):
    with pytest.raises(ValidationError):
        EvidenceStore.model_validate(_mutated(mutator))


@pytest.mark.parametrize(
    "mutator",
    [
        lambda d: d.update(domain="home"),
        lambda d: d["evidences"][0].update(source_type="video"),
        lambda d: d["consistency"].update(status="unknown"),
        lambda d: d.pop("claim_id"),
        lambda d: d.pop("domain"),
        lambda d: d.pop("evidences"),
        lambda d: d.pop("fraud"),
        lambda d: d.pop("consistency"),
        lambda d: d["evidences"][0].pop("evidence_id"),
        lambda d: d["evidences"][0].pop("source_type"),
        lambda d: d["evidences"][0].pop("claim"),
        lambda d: d["evidences"][0].pop("confidence"),
        lambda d: d["fraud"].pop("score"),
        lambda d: d["fraud"].pop("signals"),
        lambda d: d["consistency"].pop("status"),
        lambda d: d["consistency"].pop("issues"),
    ],
)
def test_invalid_enum_or_missing_required_rejected(mutator):
    with pytest.raises(ValidationError):
        EvidenceStore.model_validate(_mutated(mutator))


def test_optional_fields_may_be_omitted():
    def mutator(d):
        d["evidences"][0].pop("source_ref")
        d["evidences"][0].pop("attributes")

    store = EvidenceStore.model_validate(_mutated(mutator))
    assert store.evidences[0].source_ref == ""
    assert store.evidences[0].attributes == {}


@pytest.mark.parametrize("source_type", ["form", "image", "pdf", "audio", "contract"])
def test_all_contract_source_types_accepted(source_type):
    data = _mutated(lambda d: d["evidences"][0].update(source_type=source_type))
    assert EvidenceStore.model_validate(data).evidences[0].source_type == source_type


@pytest.mark.parametrize("status", ["consistent", "ambiguous", "inconsistent"])
def test_all_contract_consistency_statuses_accepted(status):
    data = _mutated(lambda d: d["consistency"].update(status=status))
    assert EvidenceStore.model_validate(data).consistency.status == status
