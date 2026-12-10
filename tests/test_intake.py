"""Intake: both input formats, degraded and rejected claims."""

import json
from datetime import date
from pathlib import Path

import pytest

from vericlaim.config import SAMPLE_CLAIM, SYNTHETIC_CLAIMS
from vericlaim.intake import infer_kind, load_claim, normalize_coverage
from vericlaim.models import ErrorState

from conftest import SYN_IDS


def test_format_a_loads() -> None:
    result = load_claim(SAMPLE_CLAIM)
    assert result.status == "ok", (result.errors, result.warnings)
    claim = result.claim
    assert claim is not None
    assert claim.source_format == "A"
    assert claim.claim_id == "CLM-DEMO-001"
    assert claim.incident_date == date(2026, 11, 17)
    assert claim.declared_amount_eur == 1850
    assert claim.declared_at is not None and claim.declared_at.tzinfo is not None
    assert claim.location == "Parking public - zone A"
    assert claim.policy is not None
    assert claim.policy.policy_id == "POL-SYN-001"
    assert claim.policy.deductible_eur == 300
    assert claim.policy.coverage == ["collision_damage"]
    assert [a.kind for a in claim.attachments] == ["image", "image", "image", "document"]
    assert all(a.exists and a.readable for a in claim.attachments)


EXPECTED_B = {
    "CLM-SYN-001": ("POL-SYN-AUTO-001", 300, "collision", 2),
    "CLM-SYN-002": ("POL-SYN-AUTO-002", 500, "collision", 1),
    "CLM-SYN-003": ("POL-SYN-AUTO-003", 750, "collision", 2),
    "CLM-SYN-004": ("POL-SYN-AUTO-004", 0, "mechanical_failure", 1),
}


@pytest.mark.parametrize("claim_id", SYN_IDS)
def test_format_b_loads_with_policy(claim_id: str) -> None:
    result = load_claim(SYNTHETIC_CLAIMS, claim_id=claim_id)
    assert result.status == "ok", (result.errors, result.warnings)
    claim = result.claim
    assert claim is not None and claim.source_format == "B"
    policy_id, deductible, incident_type, n_attachments = EXPECTED_B[claim_id]
    assert claim.policy is not None
    assert claim.policy.policy_id == policy_id
    assert claim.policy.deductible_eur == deductible
    assert claim.incident_type == incident_type
    assert len(claim.attachments) == n_attachments
    assert all(a.exists and a.readable for a in claim.attachments)
    assert all(a.path.is_absolute() for a in claim.attachments)


def test_format_b_requires_claim_id() -> None:
    result = load_claim(SYNTHETIC_CLAIMS)
    assert result.status == "rejected"
    assert result.errors[0].state == ErrorState.INVALID_INPUT


def test_format_b_unknown_claim_id_rejected() -> None:
    result = load_claim(SYNTHETIC_CLAIMS, claim_id="CLM-NOPE")
    assert result.status == "rejected" and result.claim is None


def test_missing_attachment_is_degraded(sample_dir_copy: Path) -> None:
    (sample_dir_copy / "damage-rear-view.svg").unlink()
    result = load_claim(sample_dir_copy / "claim.json")
    assert result.status == "degraded"
    assert result.claim is not None
    missing = [a for a in result.claim.attachments if not a.exists]
    assert [a.path.name for a in missing] == ["damage-rear-view.svg"]
    assert missing[0].issue == "missing"
    assert any("damage-rear-view.svg" in w for w in result.warnings)


def test_format_b_missing_attachment_is_degraded(synthetic_copy: Path) -> None:
    (synthetic_copy.parent / "sample-claim" / "repair-estimate.txt").unlink()
    result = load_claim(synthetic_copy / "claims.json", claim_id="CLM-SYN-001")
    assert result.status == "degraded"
    assert result.claim is not None
    assert [a.exists for a in result.claim.attachments] == [True, False]


def test_malformed_json_rejected(tmp_path: Path) -> None:
    bad = tmp_path / "claim.json"
    bad.write_text('{"claim_id": "X", "incident": {', encoding="utf-8")
    result = load_claim(bad)
    assert result.status == "rejected"
    assert result.claim is None
    assert result.errors[0].state == ErrorState.INVALID_INPUT
    assert "malformed JSON" in result.errors[0].detail


def _write_claim(tmp_path: Path, data: dict) -> Path:
    path = tmp_path / "claim.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _base_claim() -> dict:
    return json.loads(SAMPLE_CLAIM.read_text(encoding="utf-8"))


def test_missing_claim_id_rejected(tmp_path: Path) -> None:
    data = _base_claim()
    del data["claim_id"]
    result = load_claim(_write_claim(tmp_path, data))
    assert result.status == "rejected"
    assert result.errors[-1].state == ErrorState.INVALID_INPUT


def test_unparseable_date_rejected(tmp_path: Path) -> None:
    data = _base_claim()
    data["incident"]["date"] = "17/13/2026"
    result = load_claim(_write_claim(tmp_path, data))
    assert result.status == "rejected"
    assert "incident.date" in result.errors[-1].detail


def test_non_auto_domain_rejected(tmp_path: Path) -> None:
    data = _base_claim()
    data["domain"] = "home"
    assert load_claim(_write_claim(tmp_path, data)).status == "rejected"


def test_negative_amount_rejected(tmp_path: Path) -> None:
    data = _base_claim()
    data["incident"]["estimated_amount_eur"] = -5
    assert load_claim(_write_claim(tmp_path, data)).status == "rejected"


def test_empty_attachment_is_low_quality(sample_dir_copy: Path) -> None:
    (sample_dir_copy / "repair-estimate.txt").write_bytes(b"")
    result = load_claim(sample_dir_copy / "claim.json")
    assert result.status == "degraded"
    assert result.claim is not None
    doc = next(a for a in result.claim.attachments if a.kind == "document")
    assert doc.exists and not doc.readable and doc.issue == "empty file"
    assert [e.state for e in result.errors] == [ErrorState.LOW_QUALITY]


def test_corrupt_svg_is_low_quality(sample_dir_copy: Path) -> None:
    (sample_dir_copy / "damage-left-side.svg").write_text("<svg><title>broken", encoding="utf-8")
    result = load_claim(sample_dir_copy / "claim.json")
    assert result.status == "degraded"
    assert result.errors[0].state == ErrorState.LOW_QUALITY
    assert "corrupt SVG" in result.errors[0].detail


def test_corrupt_jpeg_is_low_quality(sample_dir_copy: Path) -> None:
    data = _base_claim()
    data["attachments"].append({"type": "image", "path": "photo.jpg"})
    (sample_dir_copy / "photo.jpg").write_bytes(b"not a jpeg at all")
    (sample_dir_copy / "claim.json").write_text(json.dumps(data), encoding="utf-8")
    result = load_claim(sample_dir_copy / "claim.json")
    assert result.claim is not None
    photo = result.claim.attachments[-1]
    assert photo.kind == "image" and not photo.readable
    assert result.errors[0].state == ErrorState.LOW_QUALITY


def test_unknown_policy_is_degraded(synthetic_copy: Path) -> None:
    claims = json.loads((synthetic_copy / "claims.json").read_text(encoding="utf-8"))
    claims[0]["policy_id"] = "POL-DOES-NOT-EXIST"
    (synthetic_copy / "claims.json").write_text(json.dumps(claims), encoding="utf-8")
    result = load_claim(synthetic_copy / "claims.json", claim_id="CLM-SYN-001")
    assert result.status == "degraded"
    assert result.claim is not None and result.claim.policy is None
    assert any("POL-DOES-NOT-EXIST" in w for w in result.warnings)


def test_unsupported_attachment_type(sample_dir_copy: Path) -> None:
    data = _base_claim()
    data["attachments"] = [{"type": "other", "path": "notes.docx"}]
    (sample_dir_copy / "notes.docx").write_bytes(b"PK\x03\x04")
    (sample_dir_copy / "claim.json").write_text(json.dumps(data), encoding="utf-8")
    result = load_claim(sample_dir_copy / "claim.json")
    assert result.status == "degraded"
    assert result.claim is not None and result.claim.attachments[0].kind == "unknown"
    assert result.errors[0].state == ErrorState.INVALID_INPUT


@pytest.mark.parametrize(
    ("name", "declared", "kind"),
    [
        ("a.svg", None, "image"),
        ("a.JPG", None, "image"),
        ("a.png", None, "image"),
        ("a.pdf", None, "document"),
        ("a.txt", "pdf", "document"),
        ("a.m4a", None, "audio"),
        ("a.bin", "image", "image"),
        ("a.bin", None, "unknown"),
    ],
)
def test_infer_kind(name: str, declared: str | None, kind: str) -> None:
    assert infer_kind(Path(name), declared) == kind


def test_normalize_coverage() -> None:
    assert normalize_coverage("dommages collision") == "collision_damage"
    assert normalize_coverage("collision_damage") == "collision_damage"
    assert normalize_coverage("Third Party Liability") == "third_party_liability"
