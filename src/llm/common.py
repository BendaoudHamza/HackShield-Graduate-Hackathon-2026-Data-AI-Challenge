"""Shared helpers for LiteLLM analyzers."""

import json
import re

from pydantic import TypeAdapter

from src.schemas import EvidenceCandidate

_EVIDENCE_CANDIDATES = TypeAdapter(list[EvidenceCandidate])
_EVIDENCE_CANDIDATE = TypeAdapter(EvidenceCandidate)


def normalize_evidence_id(payload: object) -> object:
    """Normalize model IDs to lowercase kebab case before schema validation."""
    if isinstance(payload, dict) and isinstance(payload.get("evidence_id"), str):
        evidence_id = re.sub(r"[^a-z0-9]+", "-", payload["evidence_id"].lower())
        return {**payload, "evidence_id": evidence_id.strip("-")}
    return payload


def response_text(response: object) -> str:
    """Return text from a LiteLLM completion or report an invalid response."""
    choices = getattr(response, "choices", None)
    if not choices:
        raise RuntimeError("The model returned no response choices.")

    content = getattr(choices[0].message, "content", None)
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError("The model returned no text content.")

    return content


def parse_json_object(response: str, analyzer: str) -> dict:
    """Extract one JSON object from a model response with optional wrapping."""
    try:
        payload = json.loads(response)
    except json.JSONDecodeError:
        decoder = json.JSONDecoder()
        payload = None
        for start, character in enumerate(response):
            if character != "{":
                continue
            try:
                candidate, _ = decoder.raw_decode(response[start:])
            except json.JSONDecodeError:
                continue
            if isinstance(candidate, dict):
                payload = candidate
                break
        if payload is None:
            raise ValueError(
                f"{analyzer} response must contain a valid JSON object."
            )

    if not isinstance(payload, dict):
        raise ValueError(f"{analyzer} response must be a JSON object.")
    return payload


def parse_evidence_candidates(response: str) -> list[EvidenceCandidate]:
    """Parse and validate an image analyzer's JSON array response."""
    try:
        payload = json.loads(response)
    except json.JSONDecodeError as error:
        raise ValueError("Analyzer response must be valid JSON.") from error

    if not isinstance(payload, list):
        raise ValueError("Analyzer response must be a JSON array.")

    normalized = [normalize_evidence_id(item) for item in payload]
    return _EVIDENCE_CANDIDATES.validate_python(normalized)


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

    return _EVIDENCE_CANDIDATE.validate_python(normalize_evidence_id(payload))
