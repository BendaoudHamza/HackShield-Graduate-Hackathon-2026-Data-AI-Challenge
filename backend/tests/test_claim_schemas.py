import json
from datetime import date, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.schemas.claim import Attachment, Claim, Incident

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]


def valid_claim_data() -> dict:
    return {
        "claim_id": "CLM-001",
        "policy_id": "POL-001",
        "domain": "auto",
        "declared_at": "2026-11-18T09:30:00Z",
        "reported_by": "policyholder",
        "incident": {
            "date": "2026-11-17",
            "description": "Side impact while parking.",
            "type": "collision",
            "location": "Public parking area",
        },
        "estimated_amount_eur": 1850,
        "attachments": [{"type": "image", "path": "damage.svg"}],
    }


def test_valid_attachment_creation() -> None:
    attachment = Attachment(type="image", path=" damage.svg ")
    assert attachment.type == "image"
    assert attachment.path == "damage.svg"


def test_valid_incident_creation() -> None:
    incident = Incident(
        date=date(2026, 11, 17),
        description="Parking collision.",
        type="collision",
        location="Zone A",
    )
    assert incident.date == date(2026, 11, 17)
    assert incident.location == "Zone A"


def test_valid_claim_creation_and_nested_models() -> None:
    claim = Claim.model_validate(valid_claim_data())
    assert claim.claim_id == "CLM-001"
    assert isinstance(claim.incident, Incident)
    assert isinstance(claim.attachments[0], Attachment)
    assert claim.estimated_amount_eur == 1850


def test_missing_optional_fields_use_none_defaults() -> None:
    data = valid_claim_data()
    data.pop("declared_at")
    data.pop("reported_by")
    data["incident"].pop("type")
    data["incident"].pop("location")
    claim = Claim.model_validate(data)
    assert claim.declared_at is None
    assert claim.reported_by is None
    assert claim.incident.type is None
    assert claim.incident.location is None
    assert claim.policy is None


@pytest.mark.parametrize(
    "field",
    ["claim_id", "policy_id", "incident", "estimated_amount_eur", "attachments"],
)
def test_missing_required_claim_fields_are_rejected(field: str) -> None:
    data = valid_claim_data()
    data.pop(field)
    with pytest.raises(ValidationError):
        Claim.model_validate(data)


@pytest.mark.parametrize("domain", ["health", "home", "AUTO", "", None, 123])
def test_only_auto_domain_is_allowed(domain: object) -> None:
    data = valid_claim_data()
    data["domain"] = domain
    with pytest.raises(ValidationError):
        Claim.model_validate(data)


def test_domain_defaults_to_auto() -> None:
    data = valid_claim_data()
    data.pop("domain")
    assert Claim.model_validate(data).domain == "auto"


@pytest.mark.parametrize("field", ["claim_id", "policy_id"])
def test_empty_identifiers_are_rejected(field: str) -> None:
    data = valid_claim_data()
    data[field] = "   "
    with pytest.raises(ValidationError):
        Claim.model_validate(data)


@pytest.mark.parametrize("field", ["date", "description"])
def test_missing_required_incident_fields_are_rejected(field: str) -> None:
    incident = valid_claim_data()["incident"]
    incident.pop(field)
    with pytest.raises(ValidationError):
        Incident.model_validate(incident)


@pytest.mark.parametrize("field", ["type", "path"])
def test_missing_required_attachment_fields_are_rejected(field: str) -> None:
    attachment = {"type": "image", "path": "damage.svg"}
    attachment.pop(field)
    with pytest.raises(ValidationError):
        Attachment.model_validate(attachment)


@pytest.mark.parametrize("invalid_date", ["not-a-date", "2026-02-30", ""])
def test_invalid_incident_dates_are_rejected(invalid_date: str) -> None:
    with pytest.raises(ValidationError):
        Incident(date=invalid_date, description="Incident")


@pytest.mark.parametrize("amount", [-1, float("nan"), float("inf"), float("-inf")])
def test_negative_or_non_finite_amounts_are_rejected(amount: float) -> None:
    data = valid_claim_data()
    data["estimated_amount_eur"] = amount
    with pytest.raises(ValidationError):
        Claim.model_validate(data)


@pytest.mark.parametrize("path", ["", "   "])
def test_empty_attachment_paths_are_rejected(path: str) -> None:
    with pytest.raises(ValidationError):
        Attachment(type="image", path=path)


def test_empty_attachment_list_is_allowed() -> None:
    data = valid_claim_data()
    data["attachments"] = []
    assert Claim.model_validate(data).attachments == []


def test_invalid_nested_attachment_is_rejected() -> None:
    data = valid_claim_data()
    data["attachments"] = [{"type": "image", "path": "  "}]
    with pytest.raises(ValidationError):
        Claim.model_validate(data)


def test_claim_json_serialization_and_deserialization() -> None:
    original = Claim.model_validate(valid_claim_data())
    encoded = original.model_dump_json()
    restored = Claim.model_validate_json(encoded)
    assert restored == original
    assert isinstance(restored.declared_at, datetime)


def test_sample_claim_format_is_representable_and_policy_is_preserved() -> None:
    source = json.loads((REPOSITORY_ROOT / "data/sample-claim/claim.json").read_text(encoding="utf-8"))
    payload = {
        "claim_id": source["claim_id"],
        "policy_id": source["policy"]["policy_id"],
        "domain": source["domain"],
        "declared_at": source["declared_at"],
        "incident": {
            "date": source["incident"]["date"],
            "description": source["incident"]["description"],
            "location": source["incident"]["location"],
        },
        "estimated_amount_eur": source["incident"]["estimated_amount_eur"],
        "attachments": source["attachments"],
        "policy": source["policy"],
    }
    claim = Claim.model_validate(payload)
    assert claim.estimated_amount_eur == 1850
    assert claim.policy == source["policy"]
    assert [attachment.path for attachment in claim.attachments] == [
        attachment["path"] for attachment in source["attachments"]
    ]


def test_synthetic_claim_format_is_representable_without_inventing_source_type() -> None:
    source_claims = json.loads(
        (REPOSITORY_ROOT / "data/synthetic-dataset/claims.json").read_text(encoding="utf-8")
    )
    for source in source_claims:
        payload = {
            "claim_id": source["claim_id"],
            "policy_id": source["policy_id"],
            "domain": "auto",
            "reported_by": source.get("reported_by"),
            "incident": source["incident"],
            "estimated_amount_eur": source["estimated_amount_eur"],
            # The source has paths only; 'unknown' records the absent type without guessing.
            "attachments": [{"type": "unknown", "path": path} for path in source["attachments"]],
        }
        claim = Claim.model_validate(payload)
        assert claim.claim_id == source["claim_id"]
        assert claim.declared_at is None
        assert claim.incident.location is None
        assert all(attachment.type == "unknown" for attachment in claim.attachments)
