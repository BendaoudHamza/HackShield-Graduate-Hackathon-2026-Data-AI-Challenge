"""Build and validate the EvidenceStore against contracts/evidence-store.schema.json."""

import json
from collections import Counter
from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from pydantic import ValidationError

from vericlaim.agents.base import AgentResult
from vericlaim.config import SCHEMA_PATH
from vericlaim.models import Consistency, Evidence, EvidenceStore, FraudAssessment, StageError


class EvidenceStoreError(ValueError):
    """The EvidenceStore is invalid; the pipeline must not continue with it."""


@lru_cache(maxsize=2)
def _validator(schema_path: Path = SCHEMA_PATH) -> Draft202012Validator:
    schema = json.loads(Path(schema_path).read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def validate_store_dict(data: dict[str, Any]) -> None:
    """Validate a raw EvidenceStore dict: JSON Schema plus unique evidence ids."""
    problems = [
        f"{'/'.join(map(str, e.absolute_path)) or '<root>'}: {e.message}"
        for e in sorted(_validator().iter_errors(data), key=lambda e: list(map(str, e.absolute_path)))
    ]
    evidences = data.get("evidences") if isinstance(data, dict) else None
    if isinstance(evidences, list):
        ids = Counter(e.get("evidence_id") for e in evidences if isinstance(e, dict))
        dupes = sorted(str(i) for i, n in ids.items() if n > 1)
        if dupes:
            problems.append(f"duplicate evidence_id(s): {', '.join(dupes)}")
    if problems:
        raise EvidenceStoreError("invalid EvidenceStore:\n  - " + "\n  - ".join(problems))


def store_to_dict(store: EvidenceStore) -> dict[str, Any]:
    """Serialize a store to its JSON form (None-valued optional fields omitted)."""
    return store.model_dump(mode="json", exclude_none=True)


def validate_store(store: EvidenceStore) -> dict[str, Any]:
    """Validate a store against the JSON Schema and return its JSON form."""
    data = store_to_dict(store)
    validate_store_dict(data)
    return data


def build_evidence_store(
    claim_id: str,
    sources: Iterable[AgentResult | list[Evidence]],
    fraud: FraudAssessment | None = None,
    consistency: Consistency | None = None,
    errors: Iterable[StageError] = (),
) -> EvidenceStore:
    """Merge agent outputs into a validated EvidenceStore; raise EvidenceStoreError if invalid.

    `fraud` and `consistency` default to neutral placeholders that `vericlaim.consistency` and
    `vericlaim.fraud` overwrite; `errors` carries pipeline error states to the arbiter.
    """
    evidences: list[Evidence] = []
    for src in sources:
        evidences.extend(src.evidences if isinstance(src, AgentResult) else src)
    counts = Counter(e.evidence_id for e in evidences)
    dupes = sorted(i for i, n in counts.items() if n > 1)
    if dupes:
        raise EvidenceStoreError(f"duplicate evidence_id(s): {', '.join(dupes)}")
    try:
        store = EvidenceStore(
            claim_id=claim_id,
            domain="auto",
            evidences=evidences,
            fraud=fraud or FraudAssessment(score=0.0, signals=[]),
            consistency=consistency or Consistency(status="consistent", issues=[]),
            errors=list(errors),
        )
    except ValidationError as exc:
        raise EvidenceStoreError(f"invalid EvidenceStore: {exc}") from exc
    validate_store(store)
    return store
