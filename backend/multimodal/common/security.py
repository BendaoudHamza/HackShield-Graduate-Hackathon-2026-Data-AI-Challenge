"""File-level safety: path confinement, size limits and content sniffing.

Document and image contents are untrusted data. Nothing here executes or
interprets them; we only decide which engine may read them.
"""

from __future__ import annotations

from backend.multimodal.common.env import getenv
import hashlib
import os
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

MAX_FILE_BYTES = int(getenv("MM_MAX_FILE_BYTES", str(20 * 1024 * 1024)))

SniffedKind = Literal["svg", "png", "jpeg", "webp", "pdf", "text", "audio", "unknown"]


class UnsafePathError(ValueError):
    """The reference escapes the allowed root or is malformed."""


@dataclass(frozen=True)
class FileCheck:
    path: Path
    kind: SniffedKind
    size_bytes: int
    sha256: str


def resolve_within(root: Path, reference: str, base: Path | None = None) -> Path:
    """Resolve `reference` (relative to `base`, default `root`) and refuse anything
    that lands outside `root` (path traversal, absolute paths, drive letters)."""
    if not reference or "\x00" in reference:
        raise UnsafePathError("Reference de fichier vide ou invalide.")
    ref = Path(reference)
    if ref.is_absolute() or ref.drive:
        raise UnsafePathError(f"Chemin absolu refuse: {reference!r}")
    root_resolved = root.resolve()
    candidate = ((base or root) / ref).resolve()
    if candidate != root_resolved and root_resolved not in candidate.parents:
        raise UnsafePathError(f"Chemin hors du dossier autorise: {reference!r}")
    return candidate


def sniff(data: bytes, suffix: str = "") -> SniffedKind:
    head = data[:512]
    if head.startswith(b"%PDF-"):
        return "pdf"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "audio"
    if head.startswith((b"ID3", b"OggS", b"fLaC")) or head[4:8] == b"ftyp":
        return "audio"
    try:
        text = head.decode("utf-8")
    except UnicodeDecodeError:
        # A multi-byte char may be cut at 512 bytes; retry shorter.
        try:
            text = head[:-4].decode("utf-8")
        except UnicodeDecodeError:
            return "unknown"
    stripped = text.lstrip("﻿ \t\r\n")
    if stripped.startswith("<svg") or (stripped.startswith("<?xml") and "<svg" in text):
        return "svg"
    if suffix.lower() == ".svg" and "<svg" in text:
        return "svg"
    printable = sum(ch.isprintable() or ch in "\r\n\t" for ch in text)
    if text and printable / len(text) > 0.95:
        return "text"
    return "unknown"


def check_file(path: Path, max_bytes: int = MAX_FILE_BYTES) -> FileCheck:
    if not path.is_file():
        raise FileNotFoundError(f"Fichier introuvable: {path.name}")
    size = path.stat().st_size
    if size == 0:
        raise ValueError(f"Fichier vide: {path.name}")
    if size > max_bytes:
        raise ValueError(f"Fichier trop volumineux ({size} octets > {max_bytes}): {path.name}")
    data = path.read_bytes()
    return FileCheck(
        path=path,
        kind=sniff(data, path.suffix),
        size_bytes=size,
        sha256=hashlib.sha256(data).hexdigest(),
    )


def slug(text: str, max_len: int = 40) -> str:
    """ASCII lowercase slug usable inside an evidence_id."""
    norm = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    norm = re.sub(r"[^a-z0-9]+", "-", norm.lower()).strip("-")
    return (norm[:max_len].strip("-")) or "item"
