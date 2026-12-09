"""Form extraction adapter: claim form JSON -> form evidences.

Implements the shared `Extractor` protocol from claimshield.models. It is
deterministic and uses no AI model. It emits one evidence per normalized field
(SHARED_INTERFACE_V1 section "Evidence exchange"). The values are what the
claimant declared and have not been verified, so each claim sentence says
"declares".

Missing fields are never emitted. Invalid values are dropped. While the
ExtractionResult envelope has no "partial" status, a form with some valid and
some invalid fields returns "ok" with only the valid observations. See the
open question in docs/INTERFACES.md compatibility review.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from claimshield.models import Evidence, ExtractionRequest, ExtractionResult

EXTRACTION_METHOD = "json_parser"
_MISSING = object()


def _is_iso_date(v: Any) -> bool:
    if not isinstance(v, str):
        return False
    try:
        date.fromisoformat(v)
        return True
    except ValueError:
        pass
    try:
        datetime.fromisoformat(v.replace("Z", "+00:00"))
        return True
    except ValueError:
        return False


def _is_amount(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0


def _is_text(v: Any) -> bool:
    return isinstance(v, str) and v.strip() != ""


# field -> (candidate JSON pointers in priority order, validator, label).
# Two layouts exist in the repo: data/sample-claim/claim.json (nested policy and
# amount) and data/synthetic-dataset/claims.json (flat policy_id and amount).
FIELD_SPECS: dict[str, tuple[list[str], Callable[[Any], bool], str]] = {
    "policy_id": (["/policy_id", "/policy/policy_id"], _is_text, "policy ID"),
    "incident_date": (["/incident/date", "/incident_date"], _is_iso_date, "incident date"),
    "incident_type": (["/incident/type", "/incident_type"], _is_text, "incident type"),
    "incident_description": (
        ["/incident/description", "/incident_description"],
        _is_text,
        "incident description",
    ),
    "incident_location": (
        ["/incident/location", "/incident_location"],
        _is_text,
        "incident location",
    ),
    "reported_date": (["/reported_date", "/declared_at"], _is_iso_date, "report date"),
    "vehicle_registration": (["/vehicle/registration"], _is_text, "vehicle registration"),
    "vehicle_make": (["/vehicle/make"], _is_text, "vehicle make"),
    "vehicle_model": (["/vehicle/model"], _is_text, "vehicle model"),
    "vehicle_vin": (["/vehicle/vin"], _is_text, "vehicle VIN"),
    "estimated_amount_eur": (
        ["/estimated_amount_eur", "/incident/estimated_amount_eur"],
        _is_amount,
        "estimated amount (EUR)",
    ),
}


def _resolve_pointer(doc: Any, pointer: str) -> Any:
    node = doc
    for part in pointer.strip("/").split("/"):
        if not isinstance(node, dict) or part not in node:
            return _MISSING
        node = node[part]
    return node


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def evidence_id(asset_id: str, field: str) -> str:
    """Stable across retries and distinct across assets."""
    return f"ev-form-{_slug(asset_id)}-{_slug(field)}"


def extract_from_mapping(request: ExtractionRequest, claim: Any, source_name: str) -> ExtractionResult:
    """Pure extraction from an already-parsed form (no file access)."""

    def failure(status: str, diagnostic: str) -> ExtractionResult:
        return ExtractionResult(request=request, status=status, evidences=[], diagnostic=diagnostic)

    if not isinstance(claim, dict):
        return failure("invalid_input", "The claim form must be a JSON object.")

    evidences: list[Evidence] = []
    rejected: list[str] = []
    for field, (pointers, is_valid, label) in FIELD_SPECS.items():
        for pointer in pointers:
            value = _resolve_pointer(claim, pointer)
            if value is _MISSING or value is None:
                continue
            if not is_valid(value):
                rejected.append(field)
                break
            try:
                evidences.append(
                    Evidence(
                        evidence_id=evidence_id(request.asset_id, field),
                        source_type="form",
                        source_ref=f"{source_name}#{pointer}",
                        claim=f"The claim form declares {label}: {value}.",
                        confidence=1.0,
                        attributes={
                            "field": field,
                            "value": value,
                            "extraction_method": EXTRACTION_METHOD,
                        },
                    )
                )
            except ValidationError:
                rejected.append(field)  # e.g. text longer than the shared bound
            break  # the first present pointer wins

    if evidences:
        return ExtractionResult(request=request, status="ok", evidences=evidences)
    if rejected:
        return failure("invalid_input", "Invalid claim form values: " + ", ".join(rejected) + ".")
    return failure("extraction_failed", "No recognised claim form field was found.")


AssetResolver = Callable[[ExtractionRequest], Path]


class FormExtractor:
    """Adapter that owns access to the form asset through `resolve`."""

    def __init__(self, resolve: AssetResolver) -> None:
        self._resolve = resolve

    async def extract(self, request: ExtractionRequest) -> ExtractionResult:
        def failure(status: str, diagnostic: str) -> ExtractionResult:
            return ExtractionResult(request=request, status=status, evidences=[], diagnostic=diagnostic)

        if request.source_type != "form":
            return failure("invalid_input", f"Form adapter cannot read {request.source_type} assets.")
        try:
            path = self._resolve(request)
            claim = json.loads(path.read_text(encoding="utf-8"))
        except (KeyError, FileNotFoundError):
            return failure("invalid_input", f"Form attachment {request.asset_id} is missing.")
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            return failure("invalid_input", f"Form attachment {request.asset_id} is not readable JSON.")
        return extract_from_mapping(request, claim, path.name)
