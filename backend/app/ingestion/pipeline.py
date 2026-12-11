from pathlib import Path, PureWindowsPath
from typing import Any

from pydantic import ValidationError

from app.ingestion.classifier import classify_file
from app.ingestion.models import IngestionError, IngestionResult, PreparedAttachment
from app.ingestion.normalizer import ClaimNormalizationError, normalize_claim
from app.ingestion.resolver import resolve_attachment
from app.schemas.claim import Claim


def ingest_claim(
    raw_claim: dict[str, Any],
    base_dir: Path,
    allowed_root: Path,
) -> IngestionResult:
    """Normalize and validate a raw claim, then prepare each attachment.

    ``base_dir`` and ``allowed_root`` must be supplied by trusted application
    code. Attachment failures are isolated; invalid claims stop before I/O.
    """
    try:
        normalized = normalize_claim(raw_claim)
    except (ClaimNormalizationError, TypeError, ValueError):
        return IngestionResult(
            status="failed",
            claim=None,
            attachments=[],
            errors=[
                IngestionError(
                    code="claim_normalization_failed",
                    stage="normalization",
                    message="Claim data could not be normalized.",
                    source_ref=None,
                    recoverable=False,
                )
            ],
        )

    try:
        claim = Claim.model_validate(normalized)
    except ValidationError:
        return IngestionResult(
            status="failed",
            claim=None,
            attachments=[],
            errors=[
                IngestionError(
                    code="claim_validation_failed",
                    stage="validation",
                    message="Claim data does not satisfy the claim contract.",
                    source_ref=None,
                    recoverable=False,
                )
            ],
        )

    source_attachments = normalized["attachments"]
    prepared: list[PreparedAttachment] = []
    errors: list[IngestionError] = []
    for index, attachment in enumerate(claim.attachments):
        source_attachment = source_attachments[index]
        source_ref = source_attachment["path"]
        declared_type = source_attachment["type"]
        safe_source_ref = _safe_source_ref(source_ref)
        try:
            resolved_path = resolve_attachment(attachment.path, base_dir, allowed_root)
        except (OSError, ValueError) as exc:
            if isinstance(exc, PermissionError):
                code = "attachment_path_unauthorized"
            elif isinstance(exc, FileNotFoundError):
                code = "attachment_not_found"
            else:
                code = "attachment_resolution_failed"
            errors.append(
                IngestionError(
                    code=code,
                    stage="resolution",
                    message="Attachment could not be securely resolved.",
                    source_ref=safe_source_ref,
                    recoverable=True,
                )
            )
            continue

        try:
            classification = classify_file(resolved_path)
        except (OSError, ValueError):
            errors.append(
                IngestionError(
                    code="attachment_classification_failed",
                    stage="classification",
                    message="Attachment format could not be verified.",
                    source_ref=safe_source_ref,
                    recoverable=True,
                )
            )
            continue

        if not _compatible_modality(attachment.type, classification.category):
            errors.append(
                IngestionError(
                    code="attachment_modality_mismatch",
                    stage="modality_validation",
                    message="Declared attachment modality is incompatible with its technical category.",
                    source_ref=safe_source_ref,
                    recoverable=True,
                )
            )
            continue

        prepared.append(
            PreparedAttachment(
                source_ref=source_ref,
                declared_type=declared_type,
                resolved_path=resolved_path,
                classification=classification,
            )
        )

    return IngestionResult(
        status="partial" if errors else "success",
        claim=claim,
        attachments=prepared,
        errors=errors,
    )


def _compatible_modality(declared_type: str, technical_category: str) -> bool:
    if declared_type == "image":
        return technical_category == "image"
    if declared_type == "pdf":
        return technical_category == "document"
    return False


def _safe_source_ref(source_ref: str) -> str | None:
    """Avoid returning absolute filesystem references in structured errors."""
    if Path(source_ref).is_absolute():
        return None
    windows_path = PureWindowsPath(source_ref)
    if windows_path.drive or windows_path.root:
        return None
    return source_ref
