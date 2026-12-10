import json
import shutil
from pathlib import Path

import pytest

from vericlaim.contracts.claim import AttachmentKind
from vericlaim.contracts.errors import ClaimLoadError, ErrorState
from vericlaim.ingest.loader import load_claim_folder, parse_claim_form
from vericlaim.ingest.policy import PolicyBook
from vericlaim.ingest.validation import validate_folder


def test_loads_sample_claim(sample_claim_dir):
    folder = load_claim_folder(sample_claim_dir)

    assert folder.form.claim_id == "CLM-DEMO-001"
    assert folder.form.amount_eur == 1850
    assert len(folder.attachments) == 4
    assert [attachment.kind for attachment in folder.attachments] == [
        AttachmentKind.IMAGE,
        AttachmentKind.IMAGE,
        AttachmentKind.IMAGE,
        AttachmentKind.DOCUMENT,
    ]
    assert all(attachment.exists for attachment in folder.attachments)


def test_missing_claim_form(tmp_path):
    with pytest.raises(ClaimLoadError) as excinfo:
        load_claim_folder(tmp_path)

    assert excinfo.value.state is ErrorState.INVALID_INPUT
    assert excinfo.value.code == "claim_form_missing"


def test_unreadable_claim_form(tmp_path):
    (tmp_path / "claim.json").write_text("{not json", encoding="utf-8")

    with pytest.raises(ClaimLoadError) as excinfo:
        load_claim_folder(tmp_path)

    assert excinfo.value.code == "claim_form_unreadable"


def test_structurally_invalid_claim_form(tmp_path):
    (tmp_path / "claim.json").write_text(json.dumps({"claim_id": "X"}), encoding="utf-8")

    with pytest.raises(ClaimLoadError) as excinfo:
        load_claim_folder(tmp_path)

    assert excinfo.value.code == "claim_form_invalid"


def test_sample_claim_has_no_issues(sample_claim_dir):
    folder = load_claim_folder(sample_claim_dir)

    issues = validate_folder(folder)

    assert issues == []


def test_corrupt_image_is_reported_not_fatal(tmp_path, sample_claim_dir):
    payload = json.loads((sample_claim_dir / "claim.json").read_text(encoding="utf-8"))
    payload["attachments"] = [{"type": "image", "path": "broken.svg"}]
    (tmp_path / "claim.json").write_text(json.dumps(payload), encoding="utf-8")
    (tmp_path / "broken.svg").write_bytes(b"<svg><path")

    folder = load_claim_folder(tmp_path)
    issues = validate_folder(folder)

    assert [issue.code for issue in issues] == ["attachment_unreadable"]
    assert issues[0].state is ErrorState.LOW_QUALITY
    assert issues[0].fatal is False


def test_missing_declared_attachments_are_reported(tmp_path, sample_claim_dir):
    shutil.copy(sample_claim_dir / "claim.json", tmp_path / "claim.json")

    folder = load_claim_folder(tmp_path)
    issues = validate_folder(folder)

    assert [issue.code for issue in issues] == ["attachment_missing"] * 4


def test_unsupported_attachment_is_reported(tmp_path, sample_claim_dir):
    payload = json.loads((sample_claim_dir / "claim.json").read_text(encoding="utf-8"))
    payload["attachments"] = [{"type": "audio", "path": "statement.mp3"}]
    (tmp_path / "claim.json").write_text(json.dumps(payload), encoding="utf-8")
    (tmp_path / "statement.mp3").write_bytes(b"ID3placeholder")

    folder = load_claim_folder(tmp_path)
    issues = validate_folder(folder)

    assert [issue.code for issue in issues] == ["attachment_type_unsupported"]


def test_synthetic_claim_shape_is_normalised(synthetic_dir):
    payload = json.loads((synthetic_dir / "claims.json").read_text(encoding="utf-8"))
    claim = next(c for c in payload if c["claim_id"] == "CLM-SYN-001")

    form = parse_claim_form(claim)

    assert form.amount_eur == 1850
    assert len(form.attachments) == 2
    assert form.attachments[0].path.endswith("damage-left-side.svg")
    assert form.attachments[1].path.endswith("repair-estimate.txt")
    assert form.effective_policy_id == "POL-SYN-AUTO-001"


def test_policy_book_resolves_synthetic_policies(synthetic_dir):
    book = PolicyBook.from_json(synthetic_dir / "policies.json")

    assert len(book) == 4
    policy = book.get("POL-SYN-AUTO-001")
    assert policy is not None
    assert policy.deductible_eur == 300
    assert "collision_damage" in policy.coverage
    assert book.get("POL-UNKNOWN") is None
