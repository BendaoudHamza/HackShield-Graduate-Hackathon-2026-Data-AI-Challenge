import copy
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.ingestion.loader import load_claim, load_claims
from app.ingestion.normalizer import ClaimNormalizationError, normalize_claim
from app.schemas.claim import Claim

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_CLAIM_PATH = REPOSITORY_ROOT / "data/sample-claim/claim.json"
SYNTHETIC_CLAIMS_PATH = REPOSITORY_ROOT / "data/synthetic-dataset/claims.json"


def canonical_claim() -> dict:
    return {
        "claim_id": "CLM-CANONICAL-001",
        "policy_id": "POL-CANONICAL-001",
        "domain": "auto",
        "declared_at": "2026-11-18T09:30:00Z",
        "reported_by": "policyholder",
        "incident": {
            "date": "2026-11-17",
            "description": "Impact while parking.",
            "type": "collision",
            "location": "Zone A",
        },
        "estimated_amount_eur": 1850,
        "attachments": [{"type": "image", "path": "damage.svg"}],
    }


def test_normalizes_and_validates_actual_demo_claim() -> None:
    raw_claim = load_claim(SAMPLE_CLAIM_PATH)
    normalized = normalize_claim(raw_claim)
    claim = Claim.model_validate(normalized)

    assert claim.claim_id == "CLM-DEMO-001"
    assert claim.policy_id == "POL-SYN-001"
    assert claim.estimated_amount_eur == 1850
    assert claim.policy == raw_claim["policy"]
    assert len(claim.attachments) == 4


@pytest.mark.parametrize("claim_index", range(4))
def test_normalizes_and_validates_each_actual_synthetic_claim(claim_index: int) -> None:
    raw_claim = load_claims(SYNTHETIC_CLAIMS_PATH)[claim_index]
    normalized = normalize_claim(raw_claim)
    claim = Claim.model_validate(normalized)

    assert claim.claim_id == raw_claim["claim_id"]
    assert claim.policy_id == raw_claim["policy_id"]
    assert claim.estimated_amount_eur == raw_claim["estimated_amount_eur"]
    assert len(claim.attachments) == len(raw_claim["attachments"])
    assert "domain" not in raw_claim
    assert "domain" not in normalized
    assert claim.domain == "auto"


def test_normalizes_nested_policy_identifier_and_preserves_policy() -> None:
    raw_claim = {
        "policy": {"policy_id": "POL-NESTED", "coverage": ["collision"], "extra": "kept"}
    }
    normalized = normalize_claim(raw_claim)
    assert normalized["policy_id"] == "POL-NESTED"
    assert normalized["policy"] == raw_claim["policy"]


def test_preserves_root_policy_identifier() -> None:
    raw_claim = {"policy_id": "POL-ROOT"}
    assert normalize_claim(raw_claim)["policy_id"] == "POL-ROOT"


def test_matching_policy_identifiers_are_accepted() -> None:
    raw_claim = {"domain": "auto", "policy_id": "POL-SAME", "policy": {"policy_id": "POL-SAME"}}
    assert normalize_claim(raw_claim) == raw_claim


def test_conflicting_policy_identifiers_raise_normalization_error() -> None:
    raw_claim = {"policy_id": "POL-ONE", "policy": {"policy_id": "POL-TWO"}}
    with pytest.raises(ClaimNormalizationError, match="policy_id.*policy.policy_id"):
        normalize_claim(raw_claim)


def test_promotes_nested_estimated_amount() -> None:
    raw_claim = {"incident": {"estimated_amount_eur": 1850}}
    assert normalize_claim(raw_claim)["estimated_amount_eur"] == 1850


def test_preserves_root_estimated_amount() -> None:
    raw_claim = {"estimated_amount_eur": 1850}
    assert normalize_claim(raw_claim)["estimated_amount_eur"] == 1850


def test_matching_estimated_amounts_are_accepted() -> None:
    raw_claim = {
        "domain": "auto",
        "estimated_amount_eur": 1850,
        "incident": {"estimated_amount_eur": 1850.0},
    }
    assert normalize_claim(raw_claim) == raw_claim


def test_conflicting_estimated_amounts_raise_normalization_error() -> None:
    raw_claim = {"estimated_amount_eur": 1850, "incident": {"estimated_amount_eur": 1900}}
    with pytest.raises(ClaimNormalizationError, match="estimated_amount_eur.*incident"):
        normalize_claim(raw_claim)


def test_structured_attachments_are_preserved() -> None:
    attachment = {"type": "contract", "path": "relative/terms.pdf", "source_note": "keep"}
    normalized = normalize_claim({"attachments": [attachment]})
    assert normalized["attachments"] == [attachment]
    assert normalized["attachments"][0] is not attachment


@pytest.mark.parametrize(
    ("path", "attachment_type"),
    [
        ("damage.svg", "image"),
        ("damage.jpg", "image"),
        ("damage.jpeg", "image"),
        ("damage.png", "image"),
        ("estimate.txt", "pdf"),
        ("estimate.pdf", "pdf"),
    ],
)
def test_string_attachments_use_supported_extension_mapping(path: str, attachment_type: str) -> None:
    assert normalize_claim({"attachments": [path]})["attachments"] == [
        {"type": attachment_type, "path": path}
    ]


def test_relative_attachment_path_is_preserved_exactly() -> None:
    path = "../sample-claim/damage-left-side.svg"
    normalized = normalize_claim({"attachments": [path]})
    assert normalized["attachments"][0]["path"] == path


def test_empty_attachment_list_is_preserved() -> None:
    assert normalize_claim({"attachments": []})["attachments"] == []


@pytest.mark.parametrize("attachment", [None, 1, [], {"path": "damage.svg"}, {"type": "image"}])
def test_unsupported_attachment_representations_raise_error(attachment: object) -> None:
    with pytest.raises(ClaimNormalizationError, match=r"attachments\[0\]"):
        normalize_claim({"attachments": [attachment]})


def test_unknown_attachment_extension_raises_error() -> None:
    with pytest.raises(ClaimNormalizationError, match=r"attachments\[0\].path"):
        normalize_claim({"attachments": ["damage.webp"]})


def test_preserves_optional_metadata_and_unknown_fields() -> None:
    raw_claim = {
        "declared_at": "2026-11-18T09:30:00Z",
        "reported_by": "policyholder",
        "future_metadata": {"source": "form", "details": [1, 2]},
        "incident": {"date": "2026-11-17", "description": "Impact", "new_fact": "retained"},
    }
    normalized = normalize_claim(raw_claim)
    assert normalized["declared_at"] == raw_claim["declared_at"]
    assert normalized["reported_by"] == raw_claim["reported_by"]
    assert normalized["future_metadata"] == raw_claim["future_metadata"]
    assert normalized["incident"]["new_fact"] == "retained"


def test_does_not_fill_missing_required_fields_or_rewrite_invalid_values() -> None:
    raw_claim = {"claim_id": "", "estimated_amount_eur": -5, "incident": {"date": "bad"}}
    normalized = normalize_claim(raw_claim)
    assert normalized == raw_claim
    assert "policy_id" not in normalized
    assert "domain" not in normalized
    with pytest.raises(ValidationError):
        Claim.model_validate(normalized)


def test_normalization_does_not_mutate_input_or_share_nested_mutable_data() -> None:
    raw_claim = {
        "policy": {"policy_id": "POL-1", "coverage": ["collision"]},
        "incident": {"date": "2026-11-17", "details": {"source": "form"}},
        "attachments": [{"type": "image", "path": "damage.svg", "metadata": {"tag": "front"}}],
        "unknown": {"values": [1, 2]},
    }
    original = copy.deepcopy(raw_claim)

    normalized = normalize_claim(raw_claim)
    assert raw_claim == original
    assert normalized == original | {"policy_id": "POL-1"}

    normalized["policy"]["coverage"].append("theft")
    normalized["incident"]["details"]["source"] = "changed"
    normalized["attachments"][0]["metadata"]["tag"] = "changed"
    normalized["unknown"]["values"].append(3)
    assert raw_claim == original


def test_canonical_input_is_idempotent_and_deterministic() -> None:
    raw_claim = canonical_claim()
    once = normalize_claim(raw_claim)
    assert normalize_claim(once) == once
    assert normalize_claim(raw_claim) == once
    assert Claim.model_validate(once).claim_id == raw_claim["claim_id"]


def test_preserves_unknown_domain_for_downstream_validation() -> None:
    raw_claim = canonical_claim() | {"domain": "home"}
    normalized = normalize_claim(raw_claim)
    assert normalized["domain"] == "home"
    with pytest.raises(ValidationError):
        Claim.model_validate(normalized)


@pytest.mark.parametrize("domain", ["health", "home", "AUTO", "", None, 123])
def test_unsupported_explicit_domain_is_not_replaced(domain: object) -> None:
    raw_claim = canonical_claim() | {"domain": domain}
    normalized = normalize_claim(raw_claim)
    assert normalized["domain"] == domain
    with pytest.raises(ValidationError):
        Claim.model_validate(normalized)


def test_absent_domain_uses_dto_default() -> None:
    raw_claim = canonical_claim()
    raw_claim.pop("domain")
    normalized = normalize_claim(raw_claim)
    assert "domain" not in normalized
    assert Claim.model_validate(normalized).domain == "auto"


def test_unknown_top_level_fields_are_retained_by_normalizer_but_ignored_by_claim_dto() -> None:
    raw_claim = canonical_claim() | {"source_specific_field": {"trace": "raw"}}
    normalized = normalize_claim(raw_claim)
    assert normalized["source_specific_field"] == {"trace": "raw"}
    validated = Claim.model_validate(normalized)
    assert "source_specific_field" not in validated.model_dump()


def test_rejects_unsupported_root_and_incident_structures() -> None:
    with pytest.raises(ClaimNormalizationError, match="raw_claim"):
        normalize_claim([])  # type: ignore[arg-type]
    with pytest.raises(ClaimNormalizationError, match="incident"):
        normalize_claim({"incident": []})


def test_normalization_is_distinct_from_pydantic_validation() -> None:
    normalized = normalize_claim({"estimated_amount_eur": "not-a-number"})
    assert normalized["estimated_amount_eur"] == "not-a-number"
    with pytest.raises(ValidationError):
        Claim.model_validate(normalized)


def test_does_not_add_unrequested_policy_data() -> None:
    source_claim = load_claims(SYNTHETIC_CLAIMS_PATH)[0]
    normalized = normalize_claim(source_claim)
    assert normalized["policy_id"] == source_claim["policy_id"]
    assert "policy" not in normalized
