"""EvidenceStore assembly and validation (Task 04).

Fraud and consistency are not analysed yet, but the official schema requires
both blocks. They are filled with clearly marked provisional values that do
NOT mean "low risk" or "consistent": the ``not_assessed`` markers say so, the
consistency status is the cautious ``ambiguous``, and the processing result
carries ``analysis_complete: false``. Later steps replace them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from vericlaim.models.evidence import ConsistencyStatus, Evidence, EvidenceStore
from vericlaim.validation import schema_errors

NOT_ASSESSED_PREFIX = "not_assessed:"
FRAUD_NOT_ASSESSED = "not_assessed: fraud aggregator not run"
CONSISTENCY_NOT_ASSESSED = "not_assessed: consistency analysis not run"
PROVISIONAL_FRAUD_SCORE = 0.0  # placeholder required by the schema, NOT a computed low-risk score


def provisional_fraud_block() -> dict[str, Any]:
    return {"score": PROVISIONAL_FRAUD_SCORE, "signals": [FRAUD_NOT_ASSESSED]}


def provisional_consistency_block() -> dict[str, Any]:
    return {"status": ConsistencyStatus.AMBIGUOUS.value, "issues": [CONSISTENCY_NOT_ASSESSED]}


def is_provisional(store: EvidenceStore) -> bool:
    """True while the fraud or consistency block is still a placeholder."""
    markers = [*store.fraud.signals, *store.consistency.issues]
    return any(str(m).startswith(NOT_ASSESSED_PREFIX) for m in markers)


def evidence_to_dict(evidence: Evidence) -> dict[str, Any]:
    """Serialise one evidence exactly as the store does (``None`` fields omitted)."""
    return evidence.model_dump(mode="json", exclude_none=True)


def assemble_store_dict(claim_id: str, evidences: list[Evidence]) -> dict[str, Any]:
    """Raw store: evidences in collection order, provisional fraud and consistency blocks."""
    return {
        "claim_id": claim_id,
        "domain": "auto",
        "evidences": [evidence_to_dict(e) for e in evidences],
        "fraud": provisional_fraud_block(),
        "consistency": provisional_consistency_block(),
    }


@dataclass
class ModelCheck:
    store: EvidenceStore | None
    errors: list[str] = field(default_factory=list)


def check_model(raw: dict[str, Any]) -> ModelCheck:
    """Pydantic validation (includes the unique-id rule). Errors as ``<field path>: <message>``."""
    try:
        return ModelCheck(EvidenceStore.model_validate(raw))
    except ValidationError as exc:
        errors = [f"{'.'.join(map(str, err['loc'])) or '$'}: {err['msg']}" for err in exc.errors()]
        return ModelCheck(None, errors)


def check_schema(raw: dict[str, Any]) -> list[str]:
    """Official JSON Schema validation. Errors as ``<json path>: <message>``."""
    return schema_errors(raw)
