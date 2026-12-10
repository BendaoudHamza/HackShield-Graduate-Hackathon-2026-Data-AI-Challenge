"""Shared helpers for LiteLLM analyzers."""

import json

from pydantic import TypeAdapter

from src.schemas import EvidenceCandidate

_EVIDENCE_CANDIDATES = TypeAdapter(list[EvidenceCandidate])
_EVIDENCE_CANDIDATE = TypeAdapter(EvidenceCandidate)


def response_text(response: object) -> str:
    """Return text from a LiteLLM completion or report an invalid response."""
    choices = getattr(response, "choices", None)
    if not choices:
        raise RuntimeError("The model returned no response choices.")

    content = getattr(choices[0].message, "content", None)
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError("The model returned no text content.")

    return content


def parse_evidence_candidates(response: str) -> list[EvidenceCandidate]:
    """Parse and validate an image analyzer's JSON array response."""
    try:
        payload = json.loads(response)
    except json.JSONDecodeError as error:
        raise ValueError("Analyzer response must be valid JSON.") from error

    if not isinstance(payload, list):
        raise ValueError("Analyzer response must be a JSON array.")

    return _EVIDENCE_CANDIDATES.validate_python(payload)


# Text analysis currently returns one evidence item per source.
# def parse_evidence_candidates(response: str) -> list[EvidenceCandidate]:
#     """Parse and validate a model's JSON array of evidence candidates."""
#     try:
#         payload = json.loads(response)
#     except json.JSONDecodeError as error:
#         raise ValueError("Analyzer response must be valid JSON.") from error

#     if not isinstance(payload, list):
#         raise ValueError("Analyzer response must be a JSON array.")

#     return _EVIDENCE_CANDIDATES.validate_python(payload)


def parse_evidence_candidate(response: str) -> EvidenceCandidate | None:
    """Parse one model evidence object, or null when none is supported."""
    try:
        payload = json.loads(response)
    except json.JSONDecodeError as error:
        raise ValueError("Analyzer response must be valid JSON.") from error

    if payload is None:
        return None

    return _EVIDENCE_CANDIDATE.validate_python(payload)
