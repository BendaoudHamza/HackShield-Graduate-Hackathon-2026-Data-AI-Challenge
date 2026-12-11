"""Unit tests for safe upload materialisation."""

from __future__ import annotations

import io
import json
import stat
import zipfile
from pathlib import Path

import pytest

from vericlaim import intake
from vericlaim.intake import (
    IntakeError,
    extract_zip,
    materialize_files,
    materialize_zip,
    read_upload_limited,
    safe_filename,
)


def sample_files(sample_claim_dir: Path) -> list[tuple[str, bytes]]:
    return [
        (path.name, path.read_bytes())
        for path in sorted(sample_claim_dir.iterdir())
        if path.is_file()
    ]


def make_zip(entries: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def claim_payload(claim_id: str, attachment: str | None = None) -> bytes:
    payload = {
        "claim_id": claim_id,
        "domain": "auto",
        "incident": {
            "date": "2026-11-17",
            "description": "Test upload.",
            "estimated_amount_eur": 100,
        },
        "policy": {
            "policy_id": "POL-SYN-001",
            "coverage": "dommages collision",
            "deductible_eur": 0,
        },
        "attachments": (
            [{"type": "document", "path": attachment}] if attachment else []
        ),
    }
    return json.dumps(payload).encode("utf-8")


def test_safe_filename_flattens_and_rejects(tmp_path):
    assert safe_filename("../../evil.txt") == "evil.txt"
    assert safe_filename("folder/claim.json") == "claim.json"
    with pytest.raises(IntakeError):
        safe_filename(".env")
    with pytest.raises(IntakeError):
        safe_filename("payload.exe")
    with pytest.raises(IntakeError):
        safe_filename("")


def test_materialize_flat_files(sample_claim_dir, tmp_path):
    claims = materialize_files(sample_files(sample_claim_dir), tmp_path)
    assert len(claims) == 1
    assert (claims[0] / "claim.json").is_file()


def test_duplicate_names_are_rejected(sample_claim_dir, tmp_path):
    files = sample_files(sample_claim_dir)
    with pytest.raises(IntakeError, match="duplicate"):
        materialize_files(files + files[:1], tmp_path)


def test_file_size_limit_is_enforced(monkeypatch, tmp_path):
    monkeypatch.setattr(intake, "MAX_FILE_BYTES", 10)
    with pytest.raises(IntakeError, match="larger than"):
        materialize_files([("claim.json", b"x" * 11)], tmp_path)


def test_zip_slip_is_rejected(tmp_path):
    data = make_zip({"../evil.txt": b"owned"})
    with pytest.raises(IntakeError, match="unsafe path"):
        extract_zip(data, tmp_path / "root")
    assert not (tmp_path / "evil.txt").exists()


def test_absolute_zip_path_is_rejected(tmp_path):
    data = make_zip({"/etc/evil.txt": b"owned"})
    with pytest.raises(IntakeError, match="unsafe path"):
        extract_zip(data, tmp_path / "root")


def test_zip_symlink_is_rejected(tmp_path):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        info = zipfile.ZipInfo("link.txt")
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        archive.writestr(info, "target.txt")
    with pytest.raises(IntakeError, match="symbolic links"):
        extract_zip(buffer.getvalue(), tmp_path / "root")


def test_materialize_zip_single_claim(sample_claim_dir, tmp_path):
    entries = {
        f"case/{path.name}": path.read_bytes()
        for path in sample_claim_dir.iterdir()
        if path.is_file()
    }
    claims = materialize_zip(make_zip(entries), tmp_path)
    assert len(claims) == 1
    assert (claims[0] / "claim.json").is_file()


def test_materialize_zip_batch(tmp_path):
    entries = {
        "a/claim.json": claim_payload("UP-A"),
        "b/claim.json": claim_payload("UP-B"),
    }
    claims = materialize_zip(make_zip(entries), tmp_path)
    assert [claim.name for claim in claims] == ["a", "b"]
    assert {claim.name for claim in claims} == {"a", "b"}


def test_attachment_cannot_escape_upload_root(tmp_path):
    entries = {
        "case/claim.json": claim_payload("UP-1", "../../secret.txt"),
    }
    with pytest.raises(IntakeError, match="escapes the uploaded dossier"):
        materialize_zip(make_zip(entries), tmp_path)


def test_zip_without_claim_is_rejected(tmp_path):
    with pytest.raises(IntakeError, match="no claim.json"):
        materialize_zip(make_zip({"readme.txt": b"hello"}), tmp_path)


def test_read_upload_limited():
    assert read_upload_limited([b"abc", b"def"], limit=6) == b"abcdef"
    with pytest.raises(IntakeError, match="larger than"):
        read_upload_limited([b"abcdef"], limit=5)
