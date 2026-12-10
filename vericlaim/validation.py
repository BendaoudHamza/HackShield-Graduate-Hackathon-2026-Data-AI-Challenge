"""Validate an EvidenceStore against the official JSON Schema and the Pydantic models.

Every component that writes an EvidenceStore should pass it through
``validate_evidence_store`` so all of them produce the same contract.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from pydantic import ValidationError

from vericlaim.config import EVIDENCE_STORE_SCHEMA_PATH
from vericlaim.models.evidence import EvidenceStore


class EvidenceStoreValidationError(ValueError):
    """Raised when a store breaks the contract. ``errors`` lists one readable line per problem."""

    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("EvidenceStore is invalid:\n" + "\n".join(f"  - {e}" for e in errors))


@lru_cache(maxsize=1)
def _validator(schema_path: Path = EVIDENCE_STORE_SCHEMA_PATH) -> Draft202012Validator:
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def schema_errors(data: dict[str, Any]) -> list[str]:
    """All official-schema violations, as ``<json path>: <message>`` lines (empty if valid)."""
    errors = sorted(_validator().iter_errors(data), key=lambda e: list(e.absolute_path))
    return [f"{e.json_path}: {e.message}" for e in errors]


def validate_evidence_store(data: dict[str, Any] | EvidenceStore) -> EvidenceStore:
    """Check a store against the official schema, then the Pydantic model.

    Accepts a raw dict (e.g. loaded from JSON) or an ``EvidenceStore``.
    Returns the validated ``EvidenceStore`` or raises ``EvidenceStoreValidationError``.
    """
    raw = data.to_json_dict() if isinstance(data, EvidenceStore) else data
    errors = schema_errors(raw)
    if errors:
        raise EvidenceStoreValidationError([f"schema {e}" for e in errors])
    try:
        return EvidenceStore.model_validate(raw)
    except ValidationError as exc:
        raise EvidenceStoreValidationError(
            [f"model {'.'.join(map(str, err['loc'])) or '$'}: {err['msg']}" for err in exc.errors()]
        ) from exc


def load_evidence_store(path: str | Path) -> EvidenceStore:
    """Read a JSON file and validate it as an EvidenceStore."""
    return validate_evidence_store(json.loads(Path(path).read_text(encoding="utf-8")))
