"""Typed LLM errors. Messages are redacted so that secrets never reach logs, traces or the API."""

from __future__ import annotations

from collections.abc import Iterable

REDACTED = "***"


def redact(text: str, secrets: Iterable[str | None]) -> str:
    """Replace every non-trivial secret value found in ``text`` by ``***``."""
    for secret in secrets:
        if secret and len(secret) >= 8:
            text = text.replace(secret, REDACTED)
    return text


class LLMError(Exception):
    """Base class of all LLM errors."""


class LLMUnavailableError(LLMError):
    """The LLM is disabled (``LLM_ENABLED=false``) or not configured (no API key)."""


class LLMCallError(LLMError):
    """The provider call failed (timeout, network, HTTP error) after all retries."""

    def __init__(self, message: str, attempts: int) -> None:
        """Store the number of attempts made."""
        super().__init__(message)
        self.attempts = attempts


class LLMOutputError(LLMError):
    """The model answered, but its output never matched the response model."""

    def __init__(self, message: str, attempts: int) -> None:
        """Store the number of attempts made."""
        super().__init__(message)
        self.attempts = attempts
