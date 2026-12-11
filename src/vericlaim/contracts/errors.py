"""Typed error states shared across the pipeline."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel


class ErrorState(str, Enum):
    """The five error states recognised by the pipeline contract."""

    INVALID_INPUT = "invalid_input"
    LOW_QUALITY = "low_quality"
    EXTRACTION_FAILED = "extraction_failed"
    CITATION_INVALID = "citation_invalid"
    NEEDS_HUMAN_REVIEW = "needs_human_review"


class ValidationIssue(BaseModel):
    """A recoverable problem attached to a claim folder.

    ``fatal`` marks issues that prevent any coverage decision from being produced; the
    claim is then routed to a human with the issue recorded.
    """

    state: ErrorState
    code: str
    message: str
    attachment: str | None = None
    fatal: bool = False


class ClaimLoadError(Exception):
    """Raised when a claim folder cannot be parsed at all."""

    def __init__(self, state: ErrorState, code: str, message: str) -> None:
        super().__init__(message)
        self.state = state
        self.code = code
