"""JSON Schema validator against contracts/evidence-store.schema.json."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import jsonschema

from vericlaim.config import get_settings
from vericlaim.models.schemas import EvidenceStore


def slugify_id(raw: str) -> str:
    """Normalize an evidence suffix so `ev-<suffix>` always matches ^ev-[a-z0-9-]+$."""
    cleaned = re.sub(r"[^a-z0-9-]+", "-", raw.lower()).strip("-")
    cleaned = re.sub(r"-{2,}", "-", cleaned)
    if not cleaned:
        cleaned = "item"
    return cleaned if cleaned.startswith("ev-") else f"ev-{cleaned}"


@lru_cache(maxsize=2)
def _load_schema(schema_path: Path) -> dict[str, Any]:
    with open(schema_path, encoding="utf-8") as fp:
        return json.load(fp)


def validate_evidence_store(store: EvidenceStore, schema_path: Path | None = None) -> None:
    """Validate an EvidenceStore against the official Draft 2020-12 JSON Schema.

    Raises jsonschema.ValidationError on any mismatch.
    """
    target_path = schema_path or get_settings().schema_path
    schema = _load_schema(target_path)
    payload = store.to_contract_dict()
    validator = jsonschema.Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(payload), key=lambda e: list(e.path))
    if errors:
        first = errors[0]
        loc = ".".join(str(p) for p in first.path) or "<root>"
        raise jsonschema.ValidationError(f"EvidenceStore schema violation at {loc}: {first.message}")
