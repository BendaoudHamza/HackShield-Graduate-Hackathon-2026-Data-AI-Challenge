"""Safe materialisation of uploaded claim dossiers.

The portal and the HTTP API accept untrusted files. This module is the single
place that turns those bytes into a temporary claim folder:

- filenames are flattened and sanitised;
- only claim-relevant extensions are accepted;
- per-file, total and file-count limits are enforced;
- ZIP archives are extracted with zip-slip and decompression-bomb checks;
- every attachment declared in ``claim.json`` must resolve inside the upload
  root, so a crafted form cannot read arbitrary files from the host.

Nothing here decides whether a claim is valid: the normal loader and validation
agents still run and report missing/unsupported pieces as typed issues.
"""

from __future__ import annotations

import io
import json
import stat
import zipfile
from collections.abc import Iterable
from pathlib import Path, PurePosixPath

ALLOWED_SUFFIXES = frozenset(
    {
        ".json",
        ".txt",
        ".md",
        ".pdf",
        ".svg",
        ".png",
        ".jpg",
        ".jpeg",
        ".webp",
        ".mp3",
        ".wav",
        ".m4a",
        ".ogg",
    }
)

MAX_FILE_BYTES = 25 * 1024 * 1024
MAX_TOTAL_BYTES = 120 * 1024 * 1024
MAX_FILES = 60
MAX_CLAIMS = 25
MAX_ZIP_MEMBERS = 300
MAX_CLAIM_JSON_BYTES = 2 * 1024 * 1024

_CHUNK = 64 * 1024


class IntakeError(ValueError):
    """An uploaded dossier cannot be processed safely."""


def safe_filename(name: str) -> str:
    """Return a flat, allowed filename or raise :class:`IntakeError`."""
    candidate = (name or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    if not candidate or candidate in {".", ".."}:
        raise IntakeError("empty filename")
    if "\x00" in candidate:
        raise IntakeError("filename contains a NUL byte")
    if candidate.startswith("."):
        raise IntakeError(f"hidden files are not accepted: {candidate}")
    if len(candidate) > 140:
        raise IntakeError(f"filename is too long: {candidate[:40]}...")
    suffix = Path(candidate).suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise IntakeError(f"unsupported file type: {candidate}")
    return candidate


def _within(root: Path, target: Path) -> bool:
    try:
        target.resolve().relative_to(root.resolve())
    except ValueError:
        return False
    return True


def _write(root: Path, relative: Path, data: bytes) -> None:
    target = (root / relative).resolve()
    if not _within(root, target):
        raise IntakeError(f"path escapes the upload root: {relative}")
    if relative.is_absolute() or ".." in relative.parts:
        raise IntakeError(f"path escapes the upload root: {relative}")
    if target.exists():
        raise IntakeError(f"duplicate file in upload: {relative.as_posix()}")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)


def write_uploads(
    files: Iterable[tuple[str, bytes]],
    root: Path,
) -> list[Path]:
    """Write flat uploaded files into ``root`` under generated safe names."""
    root.mkdir(parents=True, exist_ok=True)
    seen: set[str] = set()
    written: list[Path] = []
    total = 0
    count = 0
    for name, data in files:
        count += 1
        if count > MAX_FILES:
            raise IntakeError(f"too many files (maximum {MAX_FILES})")
        filename = safe_filename(name)
        if filename in seen:
            raise IntakeError(f"duplicate filename: {filename}")
        seen.add(filename)
        if len(data) > MAX_FILE_BYTES:
            raise IntakeError(
                f"{filename} is larger than {MAX_FILE_BYTES // (1024 * 1024)} MB"
            )
        total += len(data)
        if total > MAX_TOTAL_BYTES:
            raise IntakeError(
                f"upload is larger than {MAX_TOTAL_BYTES // (1024 * 1024)} MB"
            )
        _write(root, Path(filename), data)
        written.append(root / filename)
    return written


def extract_zip(data: bytes, root: Path) -> None:
    """Extract a ZIP into ``root``, rejecting traversal, links and bombs."""
    if len(data) > MAX_TOTAL_BYTES:
        raise IntakeError(
            f"archive is larger than {MAX_TOTAL_BYTES // (1024 * 1024)} MB"
        )
    root.mkdir(parents=True, exist_ok=True)
    total = 0
    members = 0
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise IntakeError("the uploaded archive is not a valid ZIP") from exc

    with archive:
        infos = archive.infolist()
        if len(infos) > MAX_ZIP_MEMBERS:
            raise IntakeError(f"archive has too many entries (maximum {MAX_ZIP_MEMBERS})")
        for info in infos:
            members += 1
            name = info.filename.replace("\\", "/")
            if info.is_dir():
                continue
            if not name or name.startswith("/"):
                raise IntakeError(f"unsafe path in archive: {info.filename}")
            parts = PurePosixPath(name).parts
            if any(part in {"", ".", ".."} for part in parts):
                raise IntakeError(f"unsafe path in archive: {info.filename}")
            if parts[0] == "__MACOSX" or parts[-1] in {".DS_Store", "Thumbs.db"}:
                continue
            if parts[0].startswith("."):
                continue
            suffix = Path(parts[-1]).suffix.lower()
            if suffix not in ALLOWED_SUFFIXES:
                raise IntakeError(f"unsupported file type in archive: {name}")
            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode):
                raise IntakeError(f"symbolic links are not accepted: {name}")
            if info.file_size > MAX_FILE_BYTES:
                raise IntakeError(
                    f"{name} is larger than {MAX_FILE_BYTES // (1024 * 1024)} MB"
                )
            relative = Path(*parts)
            target = (root / relative).resolve()
            if not _within(root, target):
                raise IntakeError(f"path escapes the upload root: {name}")
            if target.exists():
                raise IntakeError(f"duplicate file in archive: {name}")
            target.parent.mkdir(parents=True, exist_ok=True)
            written = 0
            try:
                with archive.open(info) as source, target.open("wb") as destination:
                    while True:
                        chunk = source.read(_CHUNK)
                        if not chunk:
                            break
                        written += len(chunk)
                        total += len(chunk)
                        if written > MAX_FILE_BYTES or total > MAX_TOTAL_BYTES:
                            raise IntakeError(
                                "archive expands beyond the upload size limit"
                            )
                        destination.write(chunk)
            except (RuntimeError, NotImplementedError, zipfile.BadZipFile) as exc:
                raise IntakeError(f"cannot extract {name}: {exc}") from exc
    if members == 0:
        raise IntakeError("the uploaded archive is empty")


def find_claim_dirs(root: Path) -> list[Path]:
    """Return every folder containing a ``claim.json`` under ``root``."""
    claims = sorted(
        {
            path.parent.resolve()
            for path in root.rglob("claim.json")
            if path.is_file()
        }
    )
    return claims


def _validate_claim_root(claim_dir: Path, upload_root: Path) -> None:
    claim_path = claim_dir / "claim.json"
    if claim_path.stat().st_size > MAX_CLAIM_JSON_BYTES:
        raise IntakeError(f"claim.json is too large: {claim_dir.name}")
    try:
        payload = json.loads(claim_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise IntakeError(f"claim.json is not valid JSON: {exc}") from exc
    attachments = payload.get("attachments", []) if isinstance(payload, dict) else []
    if not isinstance(attachments, list):
        raise IntakeError("claim.json attachments must be a list")
    for item in attachments:
        if not isinstance(item, dict):
            continue
        relative = item.get("path")
        if not isinstance(relative, str) or not relative:
            continue
        resolved = (claim_dir / relative).resolve()
        if not _within(upload_root, resolved):
            raise IntakeError(
                f"attachment path escapes the uploaded dossier: {relative}"
            )
        if resolved.suffix.lower() not in ALLOWED_SUFFIXES:
            raise IntakeError(f"unsupported attachment type: {relative}")
    if not _within(upload_root, claim_dir):
        raise IntakeError("claim folder escapes the upload root")


def materialize_files(
    files: Iterable[tuple[str, bytes]],
    root: Path,
) -> list[Path]:
    """Materialise a single claim uploaded as flat files."""
    write_uploads(files, root)
    claims = find_claim_dirs(root)
    if not claims:
        raise IntakeError("claim.json is missing from the upload")
    if len(claims) > 1:
        raise IntakeError(
            "the upload contains several claim folders; use a ZIP for a batch"
        )
    _validate_claim_root(claims[0], root)
    return claims


def materialize_zip(data: bytes, root: Path) -> list[Path]:
    """Materialise one or more claims from a ZIP archive."""
    extract_zip(data, root)
    claims = find_claim_dirs(root)
    if not claims:
        raise IntakeError("no claim.json found in the archive")
    if len(claims) > MAX_CLAIMS:
        raise IntakeError(f"too many claims in the archive (maximum {MAX_CLAIMS})")
    for claim in claims:
        _validate_claim_root(claim, root)
    return claims


def read_upload_limited(
    chunks: Iterable[bytes],
    limit: int = MAX_FILE_BYTES,
) -> bytes:
    """Join chunks while enforcing a hard byte limit."""
    buffer = bytearray()
    for chunk in chunks:
        if not chunk:
            continue
        buffer.extend(chunk)
        if len(buffer) > limit:
            raise IntakeError(f"file is larger than {limit // (1024 * 1024)} MB")
    return bytes(buffer)
