"""Load a claim folder from disk."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import ValidationError

from vericlaim.contracts.claim import (
    Attachment,
    AttachmentKind,
    ClaimFolder,
    ClaimForm,
)
from vericlaim.contracts.errors import ClaimLoadError, ErrorState
from vericlaim.ingest.policy import PolicyBook

IMAGE_SUFFIXES = frozenset({".svg", ".png", ".jpg", ".jpeg", ".webp"})
PDF_SUFFIXES = frozenset({".pdf"})
DOCUMENT_SUFFIXES = frozenset({".txt", ".md"})
AUDIO_SUFFIXES = frozenset({".mp3", ".wav", ".m4a", ".ogg"})

_DECLARED_KIND = {
    "image": AttachmentKind.IMAGE,
    "photo": AttachmentKind.IMAGE,
    "pdf": AttachmentKind.PDF,
    "document": AttachmentKind.DOCUMENT,
    "audio": AttachmentKind.AUDIO,
}


def classify_attachment(path: Path, declared_type: str | None) -> AttachmentKind:
    """Classify an attachment by file suffix first, then by declared type.

    The suffix wins because the shipped data declares the repair estimate as ``pdf``
    while the file itself is a text document; what matters downstream is how the content
    can actually be parsed.
    """

    suffix = path.suffix.lower()
    if suffix in IMAGE_SUFFIXES:
        return AttachmentKind.IMAGE
    if suffix in PDF_SUFFIXES:
        return AttachmentKind.PDF
    if suffix in DOCUMENT_SUFFIXES:
        return AttachmentKind.DOCUMENT
    if suffix in AUDIO_SUFFIXES:
        return AttachmentKind.AUDIO
    if declared_type:
        return _DECLARED_KIND.get(declared_type.lower(), AttachmentKind.UNKNOWN)
    return AttachmentKind.UNKNOWN


def resolve_attachment(
    root: Path,
    relative_path: str,
    declared_type: str | None,
) -> Attachment:
    """Resolve one declared attachment against the claim folder root."""
    path = (root / relative_path).resolve()
    exists = path.is_file()
    return Attachment(
        path=path,
        relative_path=relative_path,
        kind=classify_attachment(path, declared_type),
        declared_type=declared_type,
        exists=exists,
        size_bytes=path.stat().st_size if exists else None,
    )


def parse_claim_form(payload: object) -> ClaimForm:
    """Validate a raw claim payload into a :class:`ClaimForm`."""
    return ClaimForm.model_validate(payload)


def load_claim_folder(root: Path, policy_book: PolicyBook | None = None) -> ClaimFolder:
    """Parse a claim folder from disk.

    Raises :class:`ClaimLoadError` when the folder or its claim form is unusable;
    per-attachment problems are reported by :mod:`vericlaim.ingest.validation` instead.
    """
    root = Path(root).resolve()
    if not root.is_dir():
        raise ClaimLoadError(
            ErrorState.INVALID_INPUT,
            "claim_directory_missing",
            f"{root} is not a directory",
        )

    claim_path = root / "claim.json"
    if not claim_path.is_file():
        raise ClaimLoadError(
            ErrorState.INVALID_INPUT,
            "claim_form_missing",
            f"claim.json not found under {root}",
        )

    try:
        payload = json.loads(claim_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ClaimLoadError(
            ErrorState.INVALID_INPUT,
            "claim_form_unreadable",
            f"cannot read claim.json: {exc}",
        ) from exc

    try:
        form = parse_claim_form(payload)
    except ValidationError as exc:
        raise ClaimLoadError(
            ErrorState.INVALID_INPUT,
            "claim_form_invalid",
            f"claim.json failed validation: {exc}",
        ) from exc

    attachments = [
        resolve_attachment(root, ref.path, ref.type) for ref in form.attachments
    ]
    policy = policy_book.get(form.effective_policy_id) if policy_book else None
    return ClaimFolder(root=root, form=form, attachments=attachments, policy=policy)
