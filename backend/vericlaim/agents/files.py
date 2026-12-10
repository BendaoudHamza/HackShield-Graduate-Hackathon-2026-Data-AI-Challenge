"""Attachment helpers: type detection from extensions and text extraction from documents."""

from __future__ import annotations

from pathlib import Path

from vericlaim.schemas import AttachmentType

#: Extension -> technical attachment type.
EXTENSION_TYPES: dict[str, AttachmentType] = {
    ".jpg": "image",
    ".jpeg": "image",
    ".png": "image",
    ".webp": "image",
    ".bmp": "image",
    ".svg": "image",
    ".pdf": "pdf",
    ".txt": "text",
    ".md": "text",
    ".wav": "audio",
    ".mp3": "audio",
    ".m4a": "audio",
}

#: Image extensions a raster vision model (YOLO) can read directly.
RASTER_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".webp", ".bmp"})

#: Maximum characters of document text kept for extraction (bounds LLM cost).
MAX_TEXT_CHARS = 12_000


class DocumentReadError(Exception):
    """A document exists but its text cannot be extracted."""


def detect_type(path: Path) -> AttachmentType | None:
    """Return the attachment type implied by the file extension, or ``None``."""
    return EXTENSION_TYPES.get(path.suffix.lower())


def read_document_text(path: Path) -> str:
    """Extract the text of a ``.pdf``, ``.txt`` or ``.md`` file.

    Raises:
        DocumentReadError: Unsupported extension, unreadable or corrupted file.
    """
    suffix = path.suffix.lower()
    try:
        if suffix in (".txt", ".md"):
            text = path.read_text(encoding="utf-8", errors="replace")
        elif suffix == ".pdf":
            from pypdf import PdfReader

            reader = PdfReader(str(path))
            text = "\n".join(page.extract_text() or "" for page in reader.pages)
        else:
            raise DocumentReadError(f"{path.name}: unsupported document type '{suffix}'")
    except DocumentReadError:
        raise
    except Exception as exc:  # pypdf raises many exception types on corrupted files
        raise DocumentReadError(f"{path.name}: {type(exc).__name__}: {exc}") from exc
    return text[:MAX_TEXT_CHARS]
