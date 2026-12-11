from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from app.ingestion.classifier import FileClassification
from app.schemas.claim import Claim


@dataclass(frozen=True)
class PreparedAttachment:
    """A resolved, technically classified claim attachment."""

    source_ref: str
    declared_type: str
    resolved_path: Path
    classification: FileClassification


@dataclass(frozen=True)
class IngestionError:
    """A sanitized failure from one claim or attachment ingestion stage."""

    code: str
    stage: str
    message: str
    source_ref: str | None
    recoverable: bool


@dataclass
class IngestionResult:
    """Validated claim data and the outcome of preparing its attachments."""

    status: Literal["success", "partial", "failed"]
    claim: Claim | None
    attachments: list[PreparedAttachment]
    errors: list[IngestionError]
