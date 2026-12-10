"""Detect an attachment's real type from its content, never from its extension or declared type."""

from __future__ import annotations

import hashlib
import xml.etree.ElementTree as ET
from pathlib import Path

from vericlaim.models import Attachment, DetectedType

MAX_BYTES = 30 * 1024 * 1024
MIN_PDF_TEXT_CHARS = 20
# Attachments may sit in the claim's folder or in the kit's data folder (the kit's synthetic claims point to
# ../sample-claim/). Anything else, such as an absolute path or '..' out of both, is never read.
KIT_DATA_ROOT = Path(__file__).resolve().parents[2] / "data"


def sha256_of(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def detect(data: bytes) -> tuple[DetectedType, bool, str]:
    """Return (detected_type, readable, note)."""
    if not data:
        return "unknown", False, "empty file"
    head = data[:2048]
    if head.startswith(b"%PDF"):
        try:
            import io

            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(data))
            text = "".join((page.extract_text() or "") for page in reader.pages)
        except Exception as exc:  # truncated or corrupted PDF
            return "pdf_text", False, f"unreadable PDF ({type(exc).__name__})"
        if len(text.strip()) >= MIN_PDF_TEXT_CHARS:
            return "pdf_text", True, f"{len(reader.pages)} page(s) with a text layer"
        return "pdf_scanned", True, f"{len(reader.pages)} page(s) without a text layer (OCR needed)"
    if head.startswith(b"\x89PNG\r\n\x1a\n") or head.startswith(b"\xff\xd8\xff") or head[:4] == b"RIFF":
        try:
            import io

            from PIL import Image

            with Image.open(io.BytesIO(data)) as im:
                im.verify()
            return "raster", True, "raster image"
        except ImportError:
            return "raster", True, "raster image (not verified: Pillow missing)"
        except Exception as exc:
            return "raster", False, f"corrupted image ({type(exc).__name__})"
    stripped = head.lstrip()
    if stripped.startswith(b"<svg") or (stripped.startswith(b"<?xml") and b"<svg" in head):
        try:
            ET.fromstring(data)
            return "svg", True, "SVG illustration"
        except ET.ParseError as exc:
            return "svg", False, f"malformed SVG ({exc})"
    if b"\x00" not in head:
        try:
            data.decode("utf-8")
            return "text", True, "plain text"
        except UnicodeDecodeError:
            pass
    return "unknown", False, "unsupported or binary file type"


def inspect_attachment(att: Attachment, base_dir: Path) -> tuple[Attachment, str]:
    """Resolve, hash and type-check an attachment. Returns an updated copy and a note."""
    path = (base_dir / att.path).resolve()
    allowed = [base_dir.resolve(), KIT_DATA_ROOT.resolve()]
    if not any(path.is_relative_to(root) for root in allowed):
        return att.model_copy(update={"resolved_path": None, "exists": False, "readable": False}), \
            "outside the claim folder and the kit data: not read"
    if not path.is_file():
        return att.model_copy(update={"resolved_path": None, "exists": False, "readable": False}), "file not found"
    size = path.stat().st_size
    if size > MAX_BYTES:
        return att.model_copy(update={"resolved_path": str(path), "exists": True, "readable": False}), "file too large"
    data = path.read_bytes()
    detected, readable, note = detect(data)
    return att.model_copy(update={
        "resolved_path": str(path), "exists": True, "readable": readable,
        "detected_type": detected, "sha256": sha256_of(data),
    }), note
