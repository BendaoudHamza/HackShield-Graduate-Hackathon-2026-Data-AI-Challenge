"""Attachment reference checks: safe path, supported type, exists, readable, plausible content.

Only the first bytes are read (to sniff the format); no content is extracted.
"""

from __future__ import annotations

import re
from pathlib import Path

from vericlaim.models.claim import Attachment
from vericlaim.models.intake import AttachmentCheck, AttachmentKind, AttachmentStatus

# PDF section 8-A lists .svg/.png/.jpg/.pdf/.txt; .jpeg is the same format as .jpg.
EXTENSION_KINDS: dict[str, AttachmentKind] = {
    ".svg": AttachmentKind.IMAGE,
    ".png": AttachmentKind.IMAGE,
    ".jpg": AttachmentKind.IMAGE,
    ".jpeg": AttachmentKind.IMAGE,
    ".pdf": AttachmentKind.DOCUMENT,
    ".txt": AttachmentKind.DOCUMENT,
}
HEAD_BYTES = 4096
_URL_SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*://")


def resolve_reference(ref: str, base_dir: Path, allowed_root: Path) -> Path | None:
    """Resolve ``ref`` against ``base_dir``; return None if it is not a local path inside ``allowed_root``."""
    if "\x00" in ref or _URL_SCHEME.match(ref):
        return None
    resolved = (base_dir / ref).resolve()
    return resolved if resolved.is_relative_to(allowed_root.resolve()) else None


def _content_matches(extension: str, head: bytes) -> bool:
    if extension == ".pdf":
        return head.startswith(b"%PDF-")
    if extension == ".png":
        return head.startswith(b"\x89PNG\r\n\x1a\n")
    if extension in (".jpg", ".jpeg"):
        return head.startswith(b"\xff\xd8\xff")
    if extension == ".svg":
        return b"<svg" in head.lower()
    return b"\x00" not in head  # .txt: plain text has no NUL byte


def check_attachment(attachment: Attachment, *, base_dir: Path, allowed_root: Path) -> AttachmentCheck:
    """Check one attachment reference. Never raises for a bad file; the status says what is wrong."""
    extension = Path(attachment.path).suffix.lower()
    kind = EXTENSION_KINDS.get(extension)

    def result(status: AttachmentStatus, message: str | None = None, **extra) -> AttachmentCheck:
        return AttachmentCheck(path=attachment.path, declared_type=attachment.declared_type, extension=extension,
                               kind=kind, status=status, message=message, **extra)

    resolved = resolve_reference(attachment.path, base_dir, allowed_root)
    if resolved is None:
        return result(AttachmentStatus.UNSAFE_PATH, "path is not a local file inside the allowed input directory")
    if kind is None:
        supported = ", ".join(sorted(EXTENSION_KINDS))
        return result(AttachmentStatus.UNSUPPORTED_TYPE, f"extension '{extension or '(none)'}' is not supported ({supported})",
                      resolved_path=resolved)
    if not resolved.exists():
        return result(AttachmentStatus.MISSING, "file not found", resolved_path=resolved)
    if not resolved.is_file():
        return result(AttachmentStatus.UNREADABLE, "not a regular file", resolved_path=resolved)
    try:
        size = resolved.stat().st_size
        with resolved.open("rb") as handle:
            head = handle.read(HEAD_BYTES)
    except OSError as exc:
        return result(AttachmentStatus.UNREADABLE, f"cannot read file: {exc.strerror or exc}", resolved_path=resolved)
    if size == 0:
        return result(AttachmentStatus.EMPTY, "file is empty", resolved_path=resolved, size_bytes=0)
    if not _content_matches(extension, head):
        return result(AttachmentStatus.CONTENT_MISMATCH, f"content does not look like a {extension} file",
                      resolved_path=resolved, size_bytes=size)
    return result(AttachmentStatus.OK, resolved_path=resolved, size_bytes=size)
