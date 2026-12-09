"""Form agent: claim form JSON -> form observations (v1 ExtractionAgent).

Deterministic, no AI model. One observation per normalized field. The values
are what the claimant declared and have not been verified, so each claim
sentence says "declares".

Missing fields are never emitted. A form with valid and invalid fields returns
"partial" with the valid observations and the "invalid_input" error code.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from pydantic import ValidationError

from claimshield.agents import AgentRequest, AgentResult, Observation

from ._common import AssetLoader, Run, load, slug, to_iso_date

EXTRACTION_METHOD = "json_parser"
_MISSING = object()


def _text(v: Any) -> str | None:
    return v.strip() if isinstance(v, str) and v.strip() else None


def _amount(v: Any) -> float | int | None:
    return v if type(v) in (int, float) and v >= 0 else None


# field -> (candidate JSON pointers in priority order, normalizer, label).
# A normalizer returns the normalized value, or None when the value is invalid.
# Two layouts exist in the repo: data/sample-claim/claim.json (nested policy and
# amount) and data/synthetic-dataset/claims.json (flat policy_id and amount).
FIELD_SPECS: dict[str, tuple[list[str], Callable[[Any], Any], str]] = {
    "policy_id": (["/policy_id", "/policy/policy_id"], _text, "policy ID"),
    "incident_date": (["/incident/date", "/incident_date"], to_iso_date, "incident date"),
    "incident_type": (["/incident/type", "/incident_type"], _text, "incident type"),
    "incident_description": (
        ["/incident/description", "/incident_description"], _text, "incident description",
    ),
    "incident_location": (["/incident/location", "/incident_location"], _text, "incident location"),
    "reported_date": (["/reported_date", "/declared_at"], to_iso_date, "report date"),
    "vehicle_registration": (["/vehicle/registration"], _text, "vehicle registration"),
    "vehicle_make": (["/vehicle/make"], _text, "vehicle make"),
    "vehicle_model": (["/vehicle/model"], _text, "vehicle model"),
    "vehicle_vin": (["/vehicle/vin"], _text, "vehicle VIN"),
    "estimated_amount_eur": (
        ["/estimated_amount_eur", "/incident/estimated_amount_eur"], _amount, "estimated amount (EUR)",
    ),
}


def _resolve_pointer(doc: Any, pointer: str) -> Any:
    node = doc
    for part in pointer.strip("/").split("/"):
        if not isinstance(node, dict) or part not in node:
            return _MISSING
        node = node[part]
    return node


def evidence_id(asset_id: str, field: str) -> str:
    """Stable across retries and distinct across assets."""
    return f"ev-form-{slug(asset_id)}-{slug(field)}"


def extract_from_mapping(request: AgentRequest, claim: Any, run: Run | None = None) -> AgentResult:
    """Pure extraction from an already-parsed form (no asset access)."""
    run = run or Run("form")
    if not isinstance(claim, dict):
        return run.fail("invalid_input")

    for field, (pointers, normalize, label) in FIELD_SPECS.items():
        for pointer in pointers:
            raw = _resolve_pointer(claim, pointer)
            if raw is _MISSING or raw is None:
                continue
            value = normalize(raw)
            if value is None:
                run.error("invalid_input")
                break
            attributes = {"field": field, "value": value, "extraction_method": EXTRACTION_METHOD}
            if value != raw:
                attributes["source_text"] = str(raw)  # keep the original form value
            try:
                run.evidences.append(Observation(
                    evidence_id=evidence_id(request.asset_id, field),
                    source_type="form",
                    source_ref=f"{request.source_ref}#{pointer}",
                    claim=f"The claim form declares {label}: {value}.",
                    confidence=1.0,
                    attributes=attributes,
                ))
            except ValidationError:
                run.error("invalid_input")  # e.g. text longer than the shared bound
            break  # the first present pointer wins
    return run.finish()


class FormAgent:
    agent = "form"

    def __init__(self, loader: AssetLoader) -> None:
        self._loader = loader

    async def extract(self, request: AgentRequest) -> AgentResult:
        run = Run("form")
        if request.source_type != "form":
            return run.fail("invalid_input")
        content = load(self._loader, request, run)
        if content is None:
            return run.finish()
        try:
            claim = json.loads(content.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return run.fail("invalid_input")
        return extract_from_mapping(request, claim, run)
