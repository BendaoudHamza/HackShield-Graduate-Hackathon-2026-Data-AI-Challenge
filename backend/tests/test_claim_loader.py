import json
from pathlib import Path

import pytest

from app.ingestion.loader import load_claim, load_claims

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_CLAIM = REPOSITORY_ROOT / "data/sample-claim/claim.json"
SYNTHETIC_CLAIMS = REPOSITORY_ROOT / "data/synthetic-dataset/claims.json"


def test_load_official_demo_claim_preserves_raw_data() -> None:
    claim = load_claim(SAMPLE_CLAIM)
    original = json.loads(SAMPLE_CLAIM.read_text(encoding="utf-8"))

    assert claim == original
    assert claim["policy"] == original["policy"]
    assert claim["incident"] == original["incident"]
    assert claim["attachments"] == original["attachments"]


def test_load_claim_accepts_string_path() -> None:
    claim = load_claim(str(SAMPLE_CLAIM))
    assert claim["claim_id"] == "CLM-DEMO-001"


def test_load_all_four_official_synthetic_claims() -> None:
    claims = load_claims(SYNTHETIC_CLAIMS)
    original = json.loads(SYNTHETIC_CLAIMS.read_text(encoding="utf-8"))

    assert len(claims) == 4
    assert claims == original
    assert [claim["claim_id"] for claim in claims] == [
        "CLM-SYN-001",
        "CLM-SYN-002",
        "CLM-SYN-003",
        "CLM-SYN-004",
    ]


def test_load_claims_accepts_string_path() -> None:
    claims = load_claims(str(SYNTHETIC_CLAIMS))
    assert len(claims) == 4


def test_load_claims_accepts_empty_collection(tmp_path: Path) -> None:
    path = tmp_path / "empty.json"
    path.write_text("[]", encoding="utf-8")
    assert load_claims(path) == []


def test_loader_preserves_unknown_and_missing_attributes(tmp_path: Path) -> None:
    raw_claim = {
        "claim_id": "RAW-1",
        "incident": {"unmodeled_incident_fact": {"source": "original"}},
        "unknown_attribute": [1, {"nested": True}],
    }
    path = tmp_path / "raw.json"
    path.write_text(json.dumps(raw_claim), encoding="utf-8")

    loaded = load_claim(path)
    assert loaded == raw_claim
    assert "declared_at" not in loaded
    assert "estimated_amount_eur" not in loaded


def test_loader_does_not_perform_dto_validation_or_normalization(tmp_path: Path) -> None:
    raw_claim = {"claim_id": "", "incident": {"date": "not-a-date"}, "amount": -9}
    path = tmp_path / "unvalidated.json"
    path.write_text(json.dumps(raw_claim), encoding="utf-8")

    assert load_claim(path) == raw_claim


def test_load_claim_rejects_non_object_root(tmp_path: Path) -> None:
    path = tmp_path / "array.json"
    path.write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match="JSON object"):
        load_claim(path)


def test_load_claims_rejects_non_array_root(tmp_path: Path) -> None:
    path = tmp_path / "object.json"
    path.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="JSON array"):
        load_claims(path)


@pytest.mark.parametrize("item", [None, 1, "claim", [], True])
def test_load_claims_rejects_non_object_elements(tmp_path: Path, item: object) -> None:
    path = tmp_path / "invalid_collection.json"
    path.write_text(json.dumps([item]), encoding="utf-8")
    with pytest.raises(ValueError, match="claim index 0"):
        load_claims(path)


def test_missing_file_propagates_file_not_found(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_claim(tmp_path / "missing.json")


@pytest.mark.parametrize("contents", ["{", "", "not-json"])
def test_invalid_or_empty_json_has_clear_error_and_cause(tmp_path: Path, contents: str) -> None:
    path = tmp_path / "invalid.json"
    path.write_text(contents, encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid JSON") as error:
        load_claim(path)
    assert isinstance(error.value.__cause__, json.JSONDecodeError)


def test_invalid_utf8_propagates_decode_error(tmp_path: Path) -> None:
    path = tmp_path / "invalid-encoding.json"
    path.write_bytes(b"\xff\xfe\xfa")
    with pytest.raises(UnicodeDecodeError):
        load_claim(path)


@pytest.mark.parametrize("contents", ['{"value": 1, "value": 2}', '{"nested": {"k": 1, "k": 2}}'])
def test_duplicate_object_keys_are_rejected(tmp_path: Path, contents: str) -> None:
    path = tmp_path / "duplicate.json"
    path.write_text(contents, encoding="utf-8")
    with pytest.raises(ValueError, match="Duplicate JSON object key"):
        load_claim(path)


@pytest.mark.parametrize("constant", ["NaN", "Infinity", "-Infinity"])
def test_nonstandard_json_constants_are_rejected(tmp_path: Path, constant: str) -> None:
    path = tmp_path / "nonstandard.json"
    path.write_text(f'{{"value": {constant}}}', encoding="utf-8")
    with pytest.raises(ValueError, match="Non-standard JSON constant"):
        load_claim(path)
