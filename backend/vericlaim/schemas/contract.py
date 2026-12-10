"""Conformance check of EvidenceStore documents against the official JSON Schema.

Pydantic models give typing and fast validation; this module adds a second, independent check
against ``contracts/evidence-store.schema.json`` itself, so our models cannot silently drift
from the contract shared with the organizers.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from vericlaim.config import get_settings


class ContractViolationError(ValueError):
    """Raised when a document does not conform to the EvidenceStore JSON Schema."""

    def __init__(self, errors: list[str]) -> None:
        """Store the list of readable error messages."""
        self.errors = errors
        super().__init__("EvidenceStore contract violation: " + "; ".join(errors))


@lru_cache(maxsize=4)
def _validator(schema_path: Path) -> Draft202012Validator:
    """Load and cache a validator for the schema file at ``schema_path``."""
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def contract_errors(document: dict[str, Any], schema_path: Path | None = None) -> list[str]:
    """Return readable errors of ``document`` against the schema (empty list = conforms).

    Args:
        document: A JSON-ready dict (e.g. ``EvidenceStore.to_contract_dict()``).
        schema_path: Schema to use; defaults to ``Settings.schema_path``.
    """
    validator = _validator(Path(schema_path or get_settings().schema_path))
    errors = sorted(validator.iter_errors(document), key=lambda e: list(e.absolute_path))
    return [f"{'/'.join(map(str, e.absolute_path)) or '<root>'}: {e.message}" for e in errors]


def assert_conforms(document: dict[str, Any], schema_path: Path | None = None) -> None:
    """Raise :class:`ContractViolationError` if ``document`` does not conform to the schema."""
    errors = contract_errors(document, schema_path)
    if errors:
        raise ContractViolationError(errors)
