from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from vericlaim.utils.amounts import parse_amount


FieldStatus = Literal["extracted", "missing", "not_applicable", "invalid"]


class FieldValue(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: Any = None
    status: FieldStatus = "missing"
    source_ref: str | None = None


class Attachment(BaseModel):
    """Normalized attachment reference; no file content is extracted here."""
    model_config = ConfigDict(extra="forbid")
    path: str
    declared_type: str | None = None
    actual_type: str | None = None
    source_ref: str


class Incident(BaseModel):
    model_config = ConfigDict(extra="forbid")
    date: FieldValue = Field(default_factory=FieldValue)
    type: FieldValue = Field(default_factory=FieldValue)
    location: FieldValue = Field(default_factory=FieldValue)
    description: FieldValue = Field(default_factory=FieldValue)


class ClaimForm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    claim_id: str
    domain: str = "auto"
    declared_at: FieldValue = Field(default_factory=FieldValue)
    policy_id: FieldValue = Field(default_factory=FieldValue)
    policy_coverage: FieldValue = Field(default_factory=FieldValue)
    deductible_eur: FieldValue = Field(default_factory=FieldValue)
    incident: Incident = Field(default_factory=Incident)
    estimated_amount_eur: FieldValue = Field(default_factory=FieldValue)
    reported_by: FieldValue = Field(default_factory=FieldValue)
    attachments: list[Attachment] = Field(default_factory=list)
    validation_errors: list[str] = Field(default_factory=list)


def _fv(value: Any, ref: str, *, applicable: bool = True) -> FieldValue:
    if not applicable:
        return FieldValue(value=None, status="not_applicable", source_ref=ref)
    if value is None or (isinstance(value, str) and not value.strip()):
        return FieldValue(value=None, status="missing", source_ref=ref)
    return FieldValue(value=value, status="extracted", source_ref=ref)


def _invalid(value: Any, ref: str) -> FieldValue:
    return FieldValue(value=value, status="invalid", source_ref=ref)


def _normalize_date(value: Any) -> str:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if not isinstance(value, str):
        raise ValueError("date must be a string in ISO format")
    value = value.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            pass
    raise ValueError(f"unsupported or invalid date: {value}")


def _normalize_datetime(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("declared_at must be an ISO-8601 string")
    text = value.strip()
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"invalid ISO-8601 datetime: {value}") from exc
    return parsed.isoformat().replace("+00:00", "Z")


def _normalize_amount(value: Any) -> int | float:
    return parse_amount(value)


def _validated(value: Any, ref: str, errors: list[str], normalizer) -> FieldValue:
    if value is None or (isinstance(value, str) and not value.strip()):
        return _fv(value, ref)
    try:
        return _fv(normalizer(value), ref)
    except ValueError as exc:
        errors.append(f"{ref}: {exc}")
        return _invalid(value, ref)


def _normalize_attachments(raw_attachments: Any, errors: list[str]) -> list[Attachment]:
    if raw_attachments is None:
        return []
    if not isinstance(raw_attachments, list):
        errors.append("$.attachments must be an array")
        return []

    normalized: list[Attachment] = []
    for index, item in enumerate(raw_attachments):
        ref = f"$.attachments[{index}]"
        if isinstance(item, str):
            path = item.strip()
            declared_type = None
        elif isinstance(item, dict):
            path = item.get("path")
            declared_type = item.get("type")
            if not isinstance(path, str) or not path.strip():
                errors.append(f"{ref}.path is required")
                continue
        else:
            errors.append(f"{ref} must be a path string or an object with a path")
            continue

        suffix = Path(path).suffix.lower()
        actual_type = {
            ".pdf": "pdf", ".txt": "text", ".md": "text/markdown",
            ".png": "image", ".jpg": "image", ".jpeg": "image",
            ".webp": "image", ".svg": "image", ".wav": "audio",
            ".mp3": "audio", ".m4a": "audio",
        }.get(suffix, "unknown")
        normalized.append(Attachment(
            path=path,
            declared_type=str(declared_type) if declared_type is not None else None,
            actual_type=actual_type,
            source_ref=ref,
        ))
    return normalized


def normalize_claim(raw: dict[str, Any]) -> ClaimForm:
    if not isinstance(raw, dict):
        raise ValueError("claim record must be a JSON object")

    errors: list[str] = []
    claim_id = raw.get("claim_id")
    if not isinstance(claim_id, str) or not claim_id.strip():
        raise ValueError("missing or invalid required field $.claim_id")

    incident = raw.get("incident") or {}
    policy = raw.get("policy") or {}
    form = raw.get("form") or {}
    if not isinstance(incident, dict):
        errors.append("$.incident must be an object")
        incident = {}
    if not isinstance(policy, dict):
        errors.append("$.policy must be an object")
        policy = {}
    if not isinstance(form, dict):
        errors.append("$.form must be an object")
        form = {}

    if "date" in incident:
        incident_date, date_ref = incident.get("date"), "$.incident.date"
    else:
        incident_date, date_ref = form.get("accident_date"), "$.form.accident_date"

    if "description" in incident:
        description, description_ref = incident.get("description"), "$.incident.description"
    else:
        description, description_ref = form.get("description"), "$.form.description"

    if "estimated_amount_eur" in raw:
        amount, amount_ref = raw.get("estimated_amount_eur"), "$.estimated_amount_eur"
    else:
        amount, amount_ref = incident.get("estimated_amount_eur"), "$.incident.estimated_amount_eur"

    # Support both the demo layout (nested policy object) and synthetic layout (root policy_id).
    if isinstance(raw.get("policy"), dict):
        policy_id = _fv(policy.get("policy_id"), "$.policy.policy_id")
        coverage = _fv(policy.get("coverage"), "$.policy.coverage")
        deductible = _validated(policy.get("deductible_eur"), "$.policy.deductible_eur", errors, _normalize_amount)
    else:
        policy_id = _fv(raw.get("policy_id"), "$.policy_id")
        coverage = _fv(raw.get("coverage"), "$.coverage")
        deductible = _validated(raw.get("deductible_eur"), "$.deductible_eur", errors, _normalize_amount)

    declared_at = _validated(raw.get("declared_at"), "$.declared_at", errors, _normalize_datetime)
    incident_date_field = _validated(incident_date, date_ref, errors, _normalize_date)
    amount_field = _validated(amount, amount_ref, errors, _normalize_amount)

    return ClaimForm(
        claim_id=claim_id.strip(),
        domain=str(raw.get("domain") or "auto"),
        declared_at=declared_at,
        policy_id=policy_id,
        policy_coverage=coverage,
        deductible_eur=deductible,
        incident=Incident(
            date=incident_date_field,
            type=_fv(incident.get("type"), "$.incident.type"),
            location=_fv(incident.get("location"), "$.incident.location"),
            description=_fv(description, description_ref),
        ),
        estimated_amount_eur=amount_field,
        reported_by=_fv(raw.get("reported_by"), "$.reported_by"),
        attachments=_normalize_attachments(raw.get("attachments", []), errors),
        validation_errors=errors,
    )


def extract_form(path: str | Path) -> dict[str, Any]:
    file_path = Path(path)
    if not file_path.exists() or not file_path.is_file():
        return {"status": "invalid_input", "errors": [f"File not found or not a file: {file_path}"]}
    try:
        raw = json.loads(file_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"status": "extraction_failed", "errors": [f"Invalid JSON line {exc.lineno}, column {exc.colno}: {exc.msg}"]}
    except OSError as exc:
        return {"status": "extraction_failed", "errors": [str(exc)]}

    if isinstance(raw, dict):
        try:
            data = normalize_claim(raw).model_dump(mode="json")
        except ValueError as exc:
            return {"status": "invalid_input", "errors": [str(exc)]}
        status = "validation_error" if data["validation_errors"] else "success"
        return {"status": status, "data": data, "errors": data["validation_errors"]}

    if isinstance(raw, list):
        if not raw:
            return {"status": "invalid_input", "records": [], "errors": ["Claim array is empty"]}
        records, errors = [], []
        for index, item in enumerate(raw):
            try:
                record = normalize_claim(item).model_dump(mode="json")
                records.append(record)
                errors.extend(f"record[{index}]: {e}" for e in record["validation_errors"])
            except ValueError as exc:
                errors.append(f"record[{index}]: {exc}")
        status = "invalid_input" if not records else ("validation_error" if errors else "success")
        return {"status": status, "records": records, "errors": errors,
                "total_records": len(raw), "valid_records": len(records)}

    return {"status": "invalid_input", "errors": ["Expected a JSON object or an array of claim objects"]}
