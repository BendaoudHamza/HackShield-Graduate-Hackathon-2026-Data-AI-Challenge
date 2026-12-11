import os
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.ingestion.loader import load_claim, load_claims
from app.ingestion.normalizer import normalize_claim
from app.ingestion.resolver import resolve_attachment
from app.schemas.claim import Claim

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = REPOSITORY_ROOT / "data"


def test_resolves_existing_relative_file(tmp_path: Path) -> None:
    root = tmp_path / "allowed"
    root.mkdir()
    (root / "estimate.txt").write_text("estimate", encoding="utf-8")
    assert resolve_attachment("estimate.txt", root, root) == (root / "estimate.txt").resolve()


def test_resolves_nested_relative_file_and_spaces(tmp_path: Path) -> None:
    root = tmp_path / "allowed"
    nested = root / "folder with spaces"
    nested.mkdir(parents=True)
    (nested / "estimate final.txt").write_text("estimate", encoding="utf-8")
    assert resolve_attachment(
        "folder with spaces/estimate final.txt", root, root
    ) == (nested / "estimate final.txt").resolve()


def test_resolves_legitimate_parent_directory_reference(tmp_path: Path) -> None:
    root = tmp_path / "data"
    sample = root / "sample-claim"
    synthetic = root / "synthetic-dataset"
    sample.mkdir(parents=True)
    synthetic.mkdir()
    (sample / "repair-estimate.txt").write_text("estimate", encoding="utf-8")

    from_demo = resolve_attachment("repair-estimate.txt", sample, root)
    from_synthetic = resolve_attachment("../sample-claim/repair-estimate.txt", synthetic, root)
    assert from_demo == from_synthetic


def test_unknown_extension_is_resolved_without_classification(tmp_path: Path) -> None:
    root = tmp_path / "allowed"
    root.mkdir()
    (root / "unknown.webp").write_bytes(b"not inspected")
    assert resolve_attachment("unknown.webp", root, root).name == "unknown.webp"


def test_repeated_resolution_is_deterministic(tmp_path: Path) -> None:
    root = tmp_path / "allowed"
    root.mkdir()
    (root / "file.bin").write_bytes(b"data")
    results = [resolve_attachment("file.bin", root, root) for _ in range(3)]
    assert results[0] == results[1] == results[2]


@pytest.mark.parametrize("reference", ["", "   ", "bad\0path"])
def test_rejects_empty_whitespace_and_null_references(tmp_path: Path, reference: str) -> None:
    root = tmp_path / "allowed"
    root.mkdir()
    with pytest.raises(ValueError):
        resolve_attachment(reference, root, root)


def test_rejects_missing_file(tmp_path: Path) -> None:
    root = tmp_path / "allowed"
    root.mkdir()
    with pytest.raises(FileNotFoundError, match="Attachment file does not exist"):
        resolve_attachment("missing.txt", root, root)


def test_rejects_directory_instead_of_file(tmp_path: Path) -> None:
    root = tmp_path / "allowed"
    (root / "folder").mkdir(parents=True)
    with pytest.raises(ValueError, match="regular file"):
        resolve_attachment("folder", root, root)


@pytest.mark.parametrize(
    "reference",
    [
        "/etc/passwd",
        "C:/Windows/win.ini",
        "C:relative.txt",
        "//server/share/file.txt",
        "\\\\server\\share\\file.txt",
        "\\rooted.txt",
        "folder\\file.txt",
    ],
)
def test_rejects_absolute_and_windows_style_paths(tmp_path: Path, reference: str) -> None:
    root = tmp_path / "allowed"
    root.mkdir()
    with pytest.raises(ValueError):
        resolve_attachment(reference, root, root)


def test_rejects_path_escaping_authorized_root(tmp_path: Path) -> None:
    root = tmp_path / "allowed"
    outside = tmp_path / "outside.txt"
    root.mkdir()
    outside.write_text("outside", encoding="utf-8")
    with pytest.raises(PermissionError):
        resolve_attachment("../outside.txt", root, root)


def test_rejects_sibling_directory_with_similar_name(tmp_path: Path) -> None:
    root = tmp_path / "allowed"
    sibling = tmp_path / "allowed-extra"
    root.mkdir()
    sibling.mkdir()
    (sibling / "file.txt").write_text("outside", encoding="utf-8")
    with pytest.raises(PermissionError):
        resolve_attachment("../allowed-extra/file.txt", root, root)


def test_rejects_symlink_that_resolves_outside_root(tmp_path: Path) -> None:
    root = tmp_path / "allowed"
    root.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("outside", encoding="utf-8")
    link = root / "external.txt"
    _make_symlink_or_skip(outside, link)
    with pytest.raises(PermissionError):
        resolve_attachment("external.txt", root, root)


def test_accepts_symlink_that_resolves_inside_root(tmp_path: Path) -> None:
    root = tmp_path / "allowed"
    root.mkdir()
    target = root / "target.txt"
    target.write_text("inside", encoding="utf-8")
    _make_symlink_or_skip(target, root / "alias.txt")
    assert resolve_attachment("alias.txt", root, root) == target.resolve()


def test_rejects_broken_symlink(tmp_path: Path) -> None:
    root = tmp_path / "allowed"
    root.mkdir()
    _make_symlink_or_skip(root / "missing.txt", root / "broken.txt")
    with pytest.raises(FileNotFoundError):
        resolve_attachment("broken.txt", root, root)


def test_rejects_symlink_loop(tmp_path: Path) -> None:
    root = tmp_path / "allowed"
    root.mkdir()
    first, second = root / "first", root / "second"
    _make_symlink_or_skip(second, first)
    _make_symlink_or_skip(first, second)
    with pytest.raises(ValueError, match="cannot be resolved"):
        resolve_attachment("first", root, root)


def test_rejects_invalid_base_directory(tmp_path: Path) -> None:
    root = tmp_path / "allowed"
    root.mkdir()
    with pytest.raises(ValueError, match="base_dir"):
        resolve_attachment("file.txt", root / "missing", root)


def test_rejects_base_directory_outside_root(tmp_path: Path) -> None:
    root = tmp_path / "allowed"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    with pytest.raises(PermissionError, match="base_dir"):
        resolve_attachment("file.txt", outside, root)


def test_rejects_invalid_authorized_root(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="allowed_root"):
        resolve_attachment("file.txt", tmp_path / "missing", tmp_path / "missing")


def test_rejects_authorized_root_that_is_a_file(tmp_path: Path) -> None:
    root = tmp_path / "not-a-directory"
    root.write_text("file", encoding="utf-8")
    with pytest.raises(NotADirectoryError, match="allowed_root"):
        resolve_attachment("file.txt", root, root)


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="FIFO creation is unavailable on this platform")
def test_rejects_special_file(tmp_path: Path) -> None:
    root = tmp_path / "allowed"
    root.mkdir()
    fifo = root / "pipe"
    os.mkfifo(fifo)
    with pytest.raises(ValueError, match="regular file"):
        resolve_attachment("pipe", root, root)


def test_resolves_all_actual_dataset_attachments() -> None:
    demo_raw = load_claim(REPOSITORY_ROOT / "data/sample-claim/claim.json")
    synthetic_raw = load_claims(REPOSITORY_ROOT / "data/synthetic-dataset/claims.json")
    claims = [demo_raw, *synthetic_raw]

    for raw_claim in claims:
        claim = Claim.model_validate(normalize_claim(raw_claim))
        base = (
            REPOSITORY_ROOT / "data/sample-claim"
            if claim.claim_id == "CLM-DEMO-001"
            else REPOSITORY_ROOT / "data/synthetic-dataset"
        )
        for attachment in claim.attachments:
            resolved = resolve_attachment(attachment.path, base, DATA_ROOT)
            assert resolved.is_absolute()
            assert resolved.is_file()
            assert resolved.is_relative_to(DATA_ROOT.resolve())


def test_demo_and_synthetic_references_resolve_to_same_file() -> None:
    demo = resolve_attachment("repair-estimate.txt", DATA_ROOT / "sample-claim", DATA_ROOT)
    synthetic = resolve_attachment(
        "../sample-claim/repair-estimate.txt", DATA_ROOT / "synthetic-dataset", DATA_ROOT
    )
    assert demo == synthetic


def _make_symlink_or_skip(target: Path, link: Path) -> None:
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"Symbolic link creation is unavailable: {exc}")
