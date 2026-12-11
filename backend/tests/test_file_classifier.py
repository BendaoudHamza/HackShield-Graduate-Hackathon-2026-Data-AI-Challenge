import hashlib
from pathlib import Path

import pytest

from app.ingestion.classifier import (
    FileClassification,
    _MAX_INSPECTION_BYTES,
    classify_file,
)
from app.ingestion.loader import load_claim, load_claims
from app.ingestion.normalizer import normalize_claim
from app.ingestion.resolver import resolve_attachment
from app.schemas.claim import Claim

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = REPOSITORY_ROOT / "data"


@pytest.mark.parametrize("extension", ["jpg", "jpeg"])
def test_classifies_jpeg_signature(extension: str, tmp_path: Path) -> None:
    path = tmp_path / f"photo.{extension}"
    path.write_bytes(b"\xff\xd8\xff")
    assert classify_file(path) == FileClassification("jpeg", "image/jpeg", "image")


def test_classifies_png_signature_only(tmp_path: Path) -> None:
    path = tmp_path / "image.png"
    path.write_bytes(b"\x89PNG\r\n\x1a\n")
    assert classify_file(path) == FileClassification("png", "image/png", "image")


def test_classifies_pdf_signature_only(tmp_path: Path) -> None:
    path = tmp_path / "document.pdf"
    path.write_bytes(b"%PDF-")
    assert classify_file(path) == FileClassification("pdf", "application/pdf", "document")


@pytest.mark.parametrize(
    "content",
    [
        "Repair estimate\nAmount: 1850 EUR\n",
        "Devis de réparation — montant total: 1850 €\n",
        "\ufeffSynthèse du sinistre\n",
    ],
)
def test_classifies_utf8_text_with_optional_bom(content: str, tmp_path: Path) -> None:
    path = tmp_path / "note.txt"
    path.write_text(content, encoding="utf-8")
    assert classify_file(path) == FileClassification("txt", "text/plain", "document")


def test_txt_accepts_multibyte_character_split_at_sample_boundary(tmp_path: Path) -> None:
    path = tmp_path / "boundary.txt"
    path.write_bytes(b"a" * (_MAX_INSPECTION_BYTES - 1) + "é later".encode("utf-8"))
    assert classify_file(path).file_format == "txt"


@pytest.mark.parametrize(
    "content",
    [
        b"<svg xmlns='http://www.w3.org/2000/svg'><rect/></svg>",
        b"<?xml version='1.0' encoding='UTF-8'?>\n<svg xmlns='http://www.w3.org/2000/svg'/>",
        b"  <!-- illustration -->\n<svg:svg xmlns:svg='http://www.w3.org/2000/svg'/>",
    ],
)
def test_classifies_svg_root_with_xml_prolog_comments_and_namespace(
    content: bytes, tmp_path: Path
) -> None:
    path = tmp_path / "picture.svg"
    path.write_bytes(content)
    assert classify_file(path) == FileClassification("svg", "image/svg+xml", "image")


@pytest.mark.parametrize(
    ("extension", "signature"),
    [
        ("jpg", b"%PDF-1.7"),
        ("pdf", b"\xff\xd8\xff"),
        ("png", b"%PDF-1.7"),
    ],
)
def test_rejects_binary_extension_and_signature_mismatch(
    extension: str, signature: bytes, tmp_path: Path
) -> None:
    path = tmp_path / f"renamed.{extension}"
    path.write_bytes(signature)
    with pytest.raises(ValueError, match="does not match"):
        classify_file(path)


def test_rejects_binary_content_renamed_as_txt(tmp_path: Path) -> None:
    path = tmp_path / "binary.txt"
    path.write_bytes(b"\x00\xff\x00")
    with pytest.raises(ValueError, match="null byte"):
        classify_file(path)


def test_rejects_invalid_utf8_text(tmp_path: Path) -> None:
    path = tmp_path / "invalid.txt"
    path.write_bytes(b"valid prefix \xff")
    with pytest.raises(ValueError, match="UTF-8"):
        classify_file(path)


def test_rejects_binary_control_characters_in_text(tmp_path: Path) -> None:
    path = tmp_path / "controls.txt"
    path.write_bytes(b"text\x01data")
    with pytest.raises(ValueError, match="control characters"):
        classify_file(path)


@pytest.mark.parametrize(
    "content",
    [
        b"<html><svg/></html>",
        b"<svg:svg xmlns:svg='urn:unexpected'/>",
        b"<svg>",
        b"<!DOCTYPE svg [<!ENTITY x SYSTEM 'file:///etc/passwd'>]><svg>&x;</svg>",
        b"<?xml-stylesheet href='file:///etc/passwd'?><svg/>",
    ],
)
def test_rejects_invalid_unsafe_or_unsupported_svg(content: bytes, tmp_path: Path) -> None:
    path = tmp_path / "invalid.svg"
    path.write_bytes(content)
    with pytest.raises(ValueError):
        classify_file(path)


def test_case_insensitive_extension(tmp_path: Path) -> None:
    path = tmp_path / "image.PNG"
    path.write_bytes(b"\x89PNG\r\n\x1a\n")
    assert classify_file(path).file_format == "png"


@pytest.mark.parametrize("name", ["file", "file.xyz"])
def test_rejects_missing_or_unsupported_extension(name: str, tmp_path: Path) -> None:
    path = tmp_path / name
    path.write_bytes(b"content")
    with pytest.raises(ValueError, match="extension"):
        classify_file(path)


@pytest.mark.parametrize("contents", [b"", b"\xff\xd8"])
def test_rejects_empty_and_truncated_binary_files(contents: bytes, tmp_path: Path) -> None:
    path = tmp_path / "short.jpg"
    path.write_bytes(contents)
    with pytest.raises(ValueError):
        classify_file(path)


def test_rejects_bom_only_text(tmp_path: Path) -> None:
    path = tmp_path / "empty.txt"
    path.write_bytes(b"\xef\xbb\xbf")
    with pytest.raises(ValueError, match="empty"):
        classify_file(path)


def test_rejects_missing_file(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="does not exist"):
        classify_file(tmp_path / "missing.pdf")


def test_rejects_directory_instead_of_file(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="regular file"):
        classify_file(tmp_path)


def test_reports_read_failure_without_exposing_path(monkeypatch, tmp_path: Path) -> None:
    path = tmp_path / "unreadable.txt"
    path.write_text("text", encoding="utf-8")

    def fail_open(_self, *_args, **_kwargs):
        raise PermissionError("denied")

    monkeypatch.setattr(Path, "open", fail_open)
    with pytest.raises(OSError, match="cannot be read") as error:
        classify_file(path)
    assert str(path) not in str(error.value)


def test_text_inspection_is_bounded(monkeypatch, tmp_path: Path) -> None:
    path = tmp_path / "large.txt"
    path.write_text("a" * (_MAX_INSPECTION_BYTES * 2), encoding="utf-8")
    import app.ingestion.classifier as classifier

    original = classifier._read_prefix
    requested_sizes: list[int] = []

    def recording_read(file_path: Path, size: int) -> bytes:
        requested_sizes.append(size)
        return original(file_path, size)

    monkeypatch.setattr(classifier, "_read_prefix", recording_read)
    classify_file(path)
    assert requested_sizes == [_MAX_INSPECTION_BYTES]


def test_classification_is_deterministic_and_does_not_modify_file(tmp_path: Path) -> None:
    path = tmp_path / "stable.txt"
    path.write_text("stable data", encoding="utf-8")
    before = hashlib.sha256(path.read_bytes()).digest()
    first = classify_file(path)
    second = classify_file(path)
    after = hashlib.sha256(path.read_bytes()).digest()

    assert first == second
    assert before == after


def test_classifies_every_actual_dataset_attachment_without_changing_declared_type() -> None:
    raw_claims = [
        load_claim(REPOSITORY_ROOT / "data/sample-claim/claim.json"),
        *load_claims(REPOSITORY_ROOT / "data/synthetic-dataset/claims.json"),
    ]
    classifications = []

    for raw_claim in raw_claims:
        claim = Claim.model_validate(normalize_claim(raw_claim))
        base_dir = DATA_ROOT / (
            "sample-claim" if claim.claim_id == "CLM-DEMO-001" else "synthetic-dataset"
        )
        original_types = [attachment.type for attachment in claim.attachments]
        for attachment in claim.attachments:
            resolved = resolve_attachment(attachment.path, base_dir, DATA_ROOT)
            classification = classify_file(resolved)
            classifications.append((claim.claim_id, attachment, classification))
        assert [attachment.type for attachment in claim.attachments] == original_types

    assert classifications


def test_official_txt_estimate_declared_pdf_is_classified_by_technical_format() -> None:
    raw_claim = load_claim(REPOSITORY_ROOT / "data/sample-claim/claim.json")
    claim = Claim.model_validate(normalize_claim(raw_claim))
    attachment = next(item for item in claim.attachments if item.path == "repair-estimate.txt")
    resolved = resolve_attachment(attachment.path, DATA_ROOT / "sample-claim", DATA_ROOT)

    assert attachment.type == "pdf"
    assert classify_file(resolved) == FileClassification("txt", "text/plain", "document")


def test_actual_demo_and_synthetic_references_to_shared_files_match() -> None:
    demo_path = resolve_attachment("repair-estimate.txt", DATA_ROOT / "sample-claim", DATA_ROOT)
    synthetic_path = resolve_attachment(
        "../sample-claim/repair-estimate.txt", DATA_ROOT / "synthetic-dataset", DATA_ROOT
    )
    assert demo_path == synthetic_path
    assert classify_file(demo_path) == classify_file(synthetic_path)
