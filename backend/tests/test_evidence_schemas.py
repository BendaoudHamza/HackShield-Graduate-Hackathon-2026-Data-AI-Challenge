import json
import math
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.schemas.evidence import Evidence, SourceType

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
EXPECTED_EVIDENCE_PATH = REPOSITORY_ROOT / "data" / "sample-claim" / "expected-evidence-store.json"


def _valid_evidence(**overrides: Any) -> dict[str, Any]:
    evidence = {
        "evidence_id": "ev-form-amount",
        "source_type": "form",
        "claim": "The customer declares an estimated repair cost of 1850 EUR.",
        "confidence": 1.0,
    }
    evidence.update(overrides)
    return evidence


@pytest.mark.parametrize("source_type", ["form", "image", "pdf", "audio", "contract"])
def test_accepts_every_official_source_type(source_type: SourceType) -> None:
    evidence = Evidence.model_validate(_valid_evidence(source_type=source_type))
    assert evidence.source_type == source_type
    assert evidence.model_dump()["source_type"] == source_type


def test_accepts_minimum_required_fields_and_omits_absent_optionals() -> None:
    evidence = Evidence.model_validate(_valid_evidence())
    serialized = evidence.model_dump()
    assert set(serialized) == {"evidence_id", "source_type", "claim", "confidence"}
    assert "source_ref" not in serialized
    assert "attributes" not in serialized


@pytest.mark.parametrize(
    "evidence_id",
    ["ev-form-amount", "ev-form-incident-date", "ev-pdf-estimate-amount", "ev-image-dent-001", "ev-contract-c-01"],
)
def test_accepts_ids_matching_official_pattern(evidence_id: str) -> None:
    assert Evidence.model_validate(_valid_evidence(evidence_id=evidence_id)).evidence_id == evidence_id


@pytest.mark.parametrize(
    "evidence_id",
    ["", "ev-", "form-amount", "EV-form-amount", "ev-form_amount", "ev-invalid!", "ev/amount"],
)
def test_rejects_invalid_evidence_ids(evidence_id: str) -> None:
    with pytest.raises(ValidationError):
        Evidence.model_validate(_valid_evidence(evidence_id=evidence_id))


def test_rejects_missing_evidence_identifier() -> None:
    evidence = _valid_evidence()
    evidence.pop("evidence_id")
    with pytest.raises(ValidationError):
        Evidence.model_validate(evidence)


@pytest.mark.parametrize("field", ["evidence_id", "source_type", "claim", "confidence"])
def test_rejects_each_missing_required_field(field: str) -> None:
    evidence = _valid_evidence()
    evidence.pop(field)
    with pytest.raises(ValidationError):
        Evidence.model_validate(evidence)


@pytest.mark.parametrize("source_type", ["", "video", "FORM", None, 123])
def test_rejects_invalid_source_types(source_type: Any) -> None:
    with pytest.raises(ValidationError):
        Evidence.model_validate(_valid_evidence(source_type=source_type))


@pytest.mark.parametrize("confidence", [-0.01, 1.01, float("nan"), float("inf"), float("-inf"), None, True, "0.9"])
def test_rejects_invalid_confidence(confidence: Any) -> None:
    with pytest.raises(ValidationError):
        Evidence.model_validate(_valid_evidence(confidence=confidence))


@pytest.mark.parametrize("confidence", [0, 0.45, 1])
def test_accepts_finite_confidence_inclusive_range(confidence: int | float) -> None:
    evidence = Evidence.model_validate(_valid_evidence(confidence=confidence))
    assert evidence.confidence == confidence
    assert isinstance(evidence.confidence, float)
    assert math.isfinite(evidence.confidence)


@pytest.mark.parametrize("claim", [None, 123, "", " \t\n "])
def test_rejects_missing_invalid_or_blank_claim(claim: Any) -> None:
    with pytest.raises(ValidationError):
        Evidence.model_validate(_valid_evidence(claim=claim))


def test_rejects_missing_required_claim() -> None:
    evidence = _valid_evidence()
    evidence.pop("claim")
    with pytest.raises(ValidationError):
        Evidence.model_validate(evidence)


@pytest.mark.parametrize("source_ref", ["estimated_amount_eur", "incident.date", "repair-estimate.txt#total", "../sample-claim/repair-estimate.txt", "C-01"])
def test_preserves_source_reference_exactly(source_ref: str) -> None:
    evidence = Evidence.model_validate(_valid_evidence(source_ref=source_ref))
    assert evidence.source_ref == source_ref
    assert evidence.model_dump()["source_ref"] == source_ref


def test_optional_fields_reject_explicit_null() -> None:
    for field in ("source_ref", "attributes"):
        with pytest.raises(ValidationError):
            Evidence.model_validate(_valid_evidence(**{field: None}))


@pytest.mark.parametrize("source_ref", [123, [], {"ref": "not-a-string"}])
def test_rejects_non_string_source_reference(source_ref: Any) -> None:
    with pytest.raises(ValidationError):
        Evidence.model_validate(_valid_evidence(source_ref=source_ref))


@pytest.mark.parametrize(
    "attributes",
    [
        {"amount_eur": 1850, "currency": "EUR"},
        {"document_reference": "DEV-001", "amount_eur": 1850, "metadata": {"format": "txt"}},
        {"damage_type": "dent", "bbox": [120, 150, 340, 410]},
        {"clause_id": "C-01"},
        {"nested": [{"ok": True, "value": None, "ratio": 0.25}]},
    ],
)
def test_accepts_structured_json_attributes(attributes: dict[str, Any]) -> None:
    evidence = Evidence.model_validate(_valid_evidence(attributes=attributes))
    assert evidence.attributes == attributes


@pytest.mark.parametrize("attributes", [[], "text", 123, None])
def test_rejects_non_object_or_null_attributes(attributes: Any) -> None:
    with pytest.raises(ValidationError):
        Evidence.model_validate(_valid_evidence(attributes=attributes))


@pytest.mark.parametrize(
    "attributes",
    [
        {"bad": float("nan")},
        {"bad": float("inf")},
        {"bad": {"nested": float("-inf")}},
        {1: "non-string key"},
        {"bytes": b"not JSON"},
        {"tuple": (1, 2)},
        {"set": {1, 2}},
        {"date": Path("not-json")},
    ],
)
def test_rejects_non_json_attribute_values(attributes: Any) -> None:
    with pytest.raises(ValidationError):
        Evidence.model_validate(_valid_evidence(attributes=attributes))


def test_additional_properties_are_permitted_by_official_schema() -> None:
    evidence = Evidence.model_validate(_valid_evidence(review_label="manual"))
    assert evidence.model_dump()["review_label"] == "manual"
    with pytest.raises(ValidationError):
        Evidence.model_validate(_valid_evidence(review_label=object()))


def test_serialization_round_trip_omits_absent_optionals_and_keeps_json_shape() -> None:
    source = _valid_evidence(
        source_ref="claim.json#/estimated_amount_eur",
        attributes={"amount_eur": 1850, "currency": "EUR"},
    )
    evidence = Evidence.model_validate(source)
    payload = evidence.model_dump_json()
    decoded = json.loads(payload)
    restored = Evidence.model_validate_json(payload)
    assert decoded == source
    assert restored == evidence
    assert isinstance(decoded["confidence"], (int, float))
    assert decoded["attributes"] == source["attributes"]


def test_contradictory_facts_from_different_sources_remain_independent() -> None:
    form = Evidence.model_validate(
        _valid_evidence(evidence_id="ev-form-amount", claim="The customer declares 9800 EUR.", attributes={"amount_eur": 9800})
    )
    document = Evidence.model_validate(
        _valid_evidence(
            evidence_id="ev-pdf-estimate-amount",
            source_type="pdf",
            source_ref="repair-estimate.txt",
            claim="The repair estimate indicates 1850 EUR.",
            confidence=0.99,
            attributes={"amount_eur": 1850},
        )
    )
    assert form.attributes != document.attributes
    assert form.claim != document.claim


def test_all_items_in_official_example_validate_without_modification() -> None:
    expected_store = json.loads(EXPECTED_EVIDENCE_PATH.read_text(encoding="utf-8"))
    evidence_items = expected_store["evidences"]
    validated = [Evidence.model_validate(item) for item in evidence_items]
    assert len(validated) == len(evidence_items) == 6
    assert {item.source_type for item in validated} == {"form", "pdf", "image", "contract"}
    assert [item.model_dump() for item in validated] == evidence_items
    assert expected_store["domain"] == "auto"
    assert isinstance(expected_store["fraud"], dict)
    assert isinstance(expected_store["consistency"], dict)
