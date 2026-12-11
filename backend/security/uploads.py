"""Bounded, signature-checked storage for untrusted attachments."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4


LIMITS = {
    ".jpg": 10 * 1024 * 1024,
    ".jpeg": 10 * 1024 * 1024,
    ".png": 10 * 1024 * 1024,
    ".svg": 2 * 1024 * 1024,
    ".pdf": 15 * 1024 * 1024,
    ".txt": 15 * 1024 * 1024,
    ".wav": 24 * 1024 * 1024,
    ".mp3": 24 * 1024 * 1024,
    ".m4a": 24 * 1024 * 1024,
}


@dataclass(frozen=True, slots=True)
class StoredUpload:
    attachment_id: str
    original_filename: str
    stored_path: Path
    content_type: str
    media_type: str
    size_bytes: int
    sha256: str


class UploadValidationError(ValueError):
    def __init__(self, message: str, status_code: int = 415):
        super().__init__(message)
        self.status_code = status_code


def _detected_type(content: bytes, suffix: str) -> tuple[str, str] | None:
    if content.startswith(b"\xff\xd8\xff") and suffix in {".jpg", ".jpeg"}:
        return "image/jpeg", "image"
    if content.startswith(b"\x89PNG\r\n\x1a\n") and suffix == ".png":
        return "image/png", "image"
    if suffix == ".svg":
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError:
            return None
        if "<svg" not in text.lower():
            return None
        return "image/svg+xml", "image"
    if content.startswith(b"%PDF-") and suffix == ".pdf":
        return "application/pdf", "pdf"
    if len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WAVE" and suffix == ".wav":
        return "audio/wav", "audio"
    if (content.startswith(b"ID3") or (len(content) > 1 and content[0] == 0xFF and content[1] & 0xE0 == 0xE0)) and suffix == ".mp3":
        return "audio/mpeg", "audio"
    if len(content) >= 12 and content[4:8] == b"ftyp" and suffix == ".m4a":
        return "audio/mp4", "audio"
    if suffix == ".txt":
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError:
            return None
        lowered = text.lower()
        if "\x00" in text or any(marker in lowered for marker in ("<svg", "<script", "<html", "<foreignobject", "onload=")):
            return None
        return "text/plain", "pdf"
    return None


def validate_and_store_upload(content: bytes, filename: str, storage_root: Path) -> StoredUpload:
    if not content:
        raise UploadValidationError("empty attachment", 400)
    if Path(filename).name != filename or "/" in filename or "\\" in filename or ".." in filename:
        raise UploadValidationError("unsafe filename", 400)
    suffixes = Path(filename).suffixes
    if len(suffixes) != 1:
        raise UploadValidationError("double or missing file extension")
    suffix = suffixes[0].lower()
    limit = LIMITS.get(suffix)
    if limit is None:
        raise UploadValidationError("unsupported attachment type")
    if len(content) > limit:
        raise UploadValidationError("attachment exceeds size limit", 413)
    detected = _detected_type(content, suffix)
    if detected is None:
        raise UploadValidationError("file signature does not match its extension")

    stored_content = content
    stored_suffix = suffix
    if suffix == ".svg":
        from backend.multimodal.vision.svg import SVGRejected, rasterize_svg, sanitize_svg

        try:
            sanitized, report = sanitize_svg(content.decode("utf-8"), strip_text=True)
            if report.security_violations:
                raise SVGRejected("éléments actifs ou références externes détectés")
            stored_content = rasterize_svg(sanitized)
        except (UnicodeDecodeError, SVGRejected, ImportError, OSError, ValueError) as exc:
            raise UploadValidationError(
                "SVG rejeté: la rasterisation sécurisée ne peut pas être garantie"
            ) from exc
        if not stored_content.startswith(b"\x89PNG\r\n\x1a\n"):
            raise UploadValidationError("SVG rejeté: raster PNG invalide")
        stored_suffix = ".png"
        detected = ("image/png", "image")

    root = storage_root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    attachment_id = f"att-{uuid4().hex}"
    destination = (root / f"{attachment_id}{stored_suffix}").resolve()
    if not destination.is_relative_to(root):
        raise UploadValidationError("unsafe storage destination", 400)
    destination.write_bytes(stored_content)
    content_type, media_type = detected
    return StoredUpload(
        attachment_id=attachment_id,
        original_filename=filename,
        stored_path=destination,
        content_type=content_type,
        media_type=media_type,
        size_bytes=len(stored_content),
        sha256=hashlib.sha256(stored_content).hexdigest(),
    )
