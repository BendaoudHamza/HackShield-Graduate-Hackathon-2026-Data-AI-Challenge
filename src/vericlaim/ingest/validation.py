"""Structural validation of a loaded claim folder.

Validation reports *issues* rather than aborting: every problem becomes a typed
:class:`ValidationIssue` that the pipeline records in the consistency report and uses to
route the claim. Only an unparseable claim form raises
:class:`~vericlaim.contracts.errors.ClaimLoadError`.

The checks here are structural: file presence, readability, supported attachment types
and the required form fields. Cross-document contradictions belong to the consistency
auditor.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from vericlaim.contracts.claim import Attachment, AttachmentKind, ClaimFolder
from vericlaim.contracts.errors import ErrorState, ValidationIssue


def _unreadable(attachment: Attachment, detail: str) -> ValidationIssue:
    return ValidationIssue(
        state=ErrorState.LOW_QUALITY,
        code="attachment_unreadable",
        message=f"{attachment.relative_path} cannot be analysed: {detail}",
        attachment=attachment.relative_path,
    )


def _svg_problem(path: Path) -> str | None:
    try:
        ET.parse(path)
    except (ET.ParseError, OSError) as exc:
        return str(exc)
    return None


def _raster_problem(path: Path) -> str | None:
    try:
        with Image.open(path) as image:
            image.verify()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        return str(exc)
    return None


def _check_image(attachment: Attachment) -> list[ValidationIssue]:
    if attachment.path.suffix.lower() == ".svg":
        problem = _svg_problem(attachment.path)
    else:
        problem = _raster_problem(attachment.path)
    return [_unreadable(attachment, problem)] if problem else []


def validate_folder(folder: ClaimFolder) -> list[ValidationIssue]:
    """Return every structural issue found in a loaded claim folder."""
    issues: list[ValidationIssue] = []

    if not folder.attachments:
        issues.append(
            ValidationIssue(
                state=ErrorState.INVALID_INPUT,
                code="no_attachments",
                message="the claim declares no attachments",
            )
        )

    for attachment in folder.attachments:
        if not attachment.exists:
            issues.append(
                ValidationIssue(
                    state=ErrorState.INVALID_INPUT,
                    code="attachment_missing",
                    message=f"{attachment.relative_path} is declared but missing on disk",
                    attachment=attachment.relative_path,
                )
            )
            continue
        if attachment.size_bytes == 0:
            issues.append(
                ValidationIssue(
                    state=ErrorState.LOW_QUALITY,
                    code="attachment_empty",
                    message=f"{attachment.relative_path} is empty",
                    attachment=attachment.relative_path,
                )
            )
            continue
        if attachment.kind is AttachmentKind.UNKNOWN:
            issues.append(
                ValidationIssue(
                    state=ErrorState.INVALID_INPUT,
                    code="attachment_type_unsupported",
                    message=f"{attachment.relative_path} has an unsupported format",
                    attachment=attachment.relative_path,
                )
            )
        elif attachment.kind is AttachmentKind.AUDIO:
            issues.append(
                ValidationIssue(
                    state=ErrorState.INVALID_INPUT,
                    code="attachment_type_unsupported",
                    message=(
                        f"{attachment.relative_path}: audio attachments are not "
                        "supported by this prototype"
                    ),
                    attachment=attachment.relative_path,
                )
            )
        elif attachment.kind is AttachmentKind.IMAGE:
            issues.extend(_check_image(attachment))

    if folder.form.amount_eur is None:
        issues.append(
            ValidationIssue(
                state=ErrorState.INVALID_INPUT,
                code="missing_estimated_amount",
                message="the claim does not declare an estimated amount",
            )
        )

    if folder.policy is None and folder.form.effective_policy_id is None:
        issues.append(
            ValidationIssue(
                state=ErrorState.INVALID_INPUT,
                code="missing_policy_reference",
                message="the claim does not reference a policy",
                fatal=True,
            )
        )

    return issues
