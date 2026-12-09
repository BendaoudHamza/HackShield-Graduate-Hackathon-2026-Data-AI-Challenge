"""Load and normalize incoming claims (format A and format B) into `ClaimInput`.

Format A: a single nested claim with an embedded policy and typed attachments
(data/sample-claim/claim.json). Format B: an entry of a claims array selected by
`claim_id`, policy resolved from a sibling policies.json, attachments given as path
strings relative to the claims file (data/synthetic-dataset/claims.json).
"""

import json
import re
import xml.etree.ElementTree as ET
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from vericlaim.models import Attachment, AttachmentKind, ClaimInput, ErrorState, Policy, StageError

IMAGE_EXT = {".svg", ".jpg", ".jpeg", ".png"}
DOCUMENT_EXT = {".pdf", ".txt"}
AUDIO_EXT = {".wav", ".mp3", ".m4a"}
DECLARED_TYPE_KIND: dict[str, AttachmentKind] = {
    "image": "image",
    "pdf": "document",
    "document": "document",
    "audio": "audio",
}
COVERAGE_ALIASES = {
    "dommages collision": "collision_damage",
    "collision": "collision_damage",
    "vol": "theft",
    "bris de glace": "glass",
    "responsabilite civile": "third_party_liability",
}


class IntakeResult(BaseModel):
    """Outcome of intake: a normalized claim, or a rejection with explicit errors."""

    status: Literal["ok", "degraded", "rejected"]
    claim: ClaimInput | None = None
    errors: list[StageError] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    source_path: Path


class _Rejected(Exception):
    """Fatal intake problem: the claim cannot be processed."""


def load_claim(
    path: str | Path, claim_id: str | None = None, policies_path: str | Path | None = None
) -> IntakeResult:
    """Load a claim file (format A or B) and return a validated, normalized `IntakeResult`."""
    path = Path(path)
    errors: list[StageError] = []
    warnings: list[str] = []
    try:
        raw = _read_json(path)
        claim = _normalize(raw, path, claim_id, policies_path, errors, warnings)
    except _Rejected as exc:
        errors.append(StageError(state=ErrorState.INVALID_INPUT, detail=str(exc), source=path.name))
        return IntakeResult(status="rejected", errors=errors, warnings=warnings, source_path=path)
    status: Literal["ok", "degraded"] = "degraded" if errors or warnings else "ok"
    return IntakeResult(status=status, claim=claim, errors=errors, warnings=warnings, source_path=path)


def normalize_coverage(value: str) -> str:
    """Map a coverage label to a canonical snake_case key (e.g. 'dommages collision')."""
    key = value.strip().lower()
    return COVERAGE_ALIASES.get(key, re.sub(r"[^a-z0-9]+", "_", key).strip("_"))


def infer_kind(path: Path, declared_type: str | None = None) -> AttachmentKind:
    """Infer the attachment kind from the file extension, then from the declared type."""
    suffix = path.suffix.lower()
    if suffix in IMAGE_EXT:
        return "image"
    if suffix in DOCUMENT_EXT:
        return "document"
    if suffix in AUDIO_EXT:
        return "audio"
    return DECLARED_TYPE_KIND.get((declared_type or "").lower(), "unknown")


@lru_cache(maxsize=64)
def _cached_text(path: Path, mtime_ns: int, size: int) -> str:
    """File text, cached per (path, mtime, size): a claims array is read once, not once per claim."""
    return path.read_text(encoding="utf-8")


def _read_text(path: Path) -> str:
    """UTF-8 text of a JSON input; an edited file (new mtime or size) is read again."""
    st = path.stat()
    return _cached_text(path.resolve(), st.st_mtime_ns, st.st_size)


def _read_json(path: Path) -> Any:
    try:
        text = _read_text(path)
    except (OSError, UnicodeDecodeError) as exc:
        raise _Rejected(f"cannot read claim file {path.name}: {exc}") from exc
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise _Rejected(f"malformed JSON in {path.name}: {exc}") from exc


def _normalize(
    raw: Any,
    path: Path,
    claim_id: str | None,
    policies_path: str | Path | None,
    errors: list[StageError],
    warnings: list[str],
) -> ClaimInput:
    if isinstance(raw, list):
        if claim_id is None:
            raise _Rejected(f"{path.name} contains several claims; a claim_id is required")
        matches = [c for c in raw if isinstance(c, dict) and c.get("claim_id") == claim_id]
        if not matches:
            raise _Rejected(f"claim_id {claim_id!r} not found in {path.name}")
        if len(matches) > 1:
            raise _Rejected(f"claim_id {claim_id!r} appears {len(matches)} times in {path.name}")
        raw = matches[0]
        fmt: Literal["A", "B"] = "B"
    elif isinstance(raw, dict):
        if claim_id is not None and raw.get("claim_id") != claim_id:
            raise _Rejected(f"{path.name} holds claim {raw.get('claim_id')!r}, not {claim_id!r}")
        fmt = "B" if "policy_id" in raw and not isinstance(raw.get("policy"), dict) else "A"
    else:
        raise _Rejected(f"{path.name} must contain a JSON object or an array of claims")

    cid = raw.get("claim_id")
    if not isinstance(cid, str) or not cid.strip():
        raise _Rejected("missing or empty 'claim_id'")
    domain = raw.get("domain", "auto")
    if domain != "auto":
        raise _Rejected(f"unsupported domain {domain!r}; only 'auto' is supported")
    incident = raw.get("incident")
    if not isinstance(incident, dict):
        raise _Rejected("missing 'incident' object")

    incident_date = _parse_date(incident.get("date"), "incident.date")
    description = incident.get("description")
    if not isinstance(description, str) or not description.strip():
        warnings.append("incident description is missing")
        description = ""

    if fmt == "A":
        amount_raw = incident.get("estimated_amount_eur")
        policy = _policy_from_dict(raw["policy"], warnings) if isinstance(raw.get("policy"), dict) else None
        if policy is None and "policy" not in raw:
            warnings.append("claim has no embedded policy")
        elif "policy" in raw and not isinstance(raw["policy"], dict):
            warnings.append(f"embedded policy is not an object, ignored: {raw['policy']!r}")
    else:
        amount_raw = raw.get("estimated_amount_eur")
        policies_file = Path(policies_path) if policies_path else path.parent / "policies.json"
        policy = _lookup_policy(raw.get("policy_id"), policies_file, warnings)

    attachments_raw = raw.get("attachments", [])
    if not isinstance(attachments_raw, list):
        raise _Rejected("'attachments' must be a list")
    attachments = [
        a for item in attachments_raw if (a := _attachment(item, path.parent, errors, warnings)) is not None
    ]
    if not attachments:
        warnings.append("no attachments provided")

    try:
        return ClaimInput(
            claim_id=cid.strip(),
            declared_at=_parse_datetime(raw.get("declared_at"), warnings),
            incident_date=incident_date,
            incident_type=incident.get("type") if isinstance(incident.get("type"), str) else None,
            description=description.strip(),
            location=incident.get("location") if isinstance(incident.get("location"), str) else None,
            declared_amount_eur=_parse_amount(amount_raw, "estimated_amount_eur"),
            policy=policy,
            attachments=attachments,
            reported_by=raw.get("reported_by") if isinstance(raw.get("reported_by"), str) else None,
            source_format=fmt,
            source_file=path.name,
        )
    except ValidationError as exc:
        fields = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())
        raise _Rejected(f"invalid claim fields: {fields}") from exc


def _parse_date(value: Any, field: str) -> date:
    if not isinstance(value, str):
        raise _Rejected(f"missing or non-string '{field}'")
    try:
        return date.fromisoformat(value.strip())
    except ValueError as exc:
        raise _Rejected(f"unparseable date in '{field}': {value!r}") from exc


def _parse_datetime(value: Any, warnings: list[str]) -> datetime | None:
    if value is None:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        warnings.append(f"ignored unparseable declared_at: {value!r}")
        return None


def _parse_amount(value: Any, field: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise _Rejected(f"'{field}' must be a number, got {value!r}")
    if value < 0:
        raise _Rejected(f"'{field}' must not be negative, got {value!r}")
    return float(value)


def _optional_date(value: Any, field: str, warnings: list[str]) -> date | None:
    if value is None:
        return None
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        warnings.append(f"ignored unparseable policy date {field}: {value!r}")
        return None


def _policy_from_dict(data: dict[str, Any], warnings: list[str]) -> Policy | None:
    coverage_raw = data.get("coverage", [])
    coverage_list = [coverage_raw] if isinstance(coverage_raw, str) else coverage_raw
    if not isinstance(coverage_list, list):
        coverage_list = []
    try:
        return Policy(
            policy_id=data.get("policy_id", ""),
            product=data.get("product"),
            effective_from=_optional_date(data.get("effective_from"), "effective_from", warnings),
            effective_to=_optional_date(data.get("effective_to"), "effective_to", warnings),
            coverage=[normalize_coverage(c) for c in coverage_list if isinstance(c, str)],
            deductible_eur=data.get("deductible_eur", 0),
        )
    except ValidationError as exc:
        warnings.append(f"invalid policy data, policy ignored: {exc.error_count()} error(s)")
        return None


def _lookup_policy(policy_id: Any, policies_file: Path, warnings: list[str]) -> Policy | None:
    if not isinstance(policy_id, str) or not policy_id:
        warnings.append("claim has no policy_id")
        return None
    try:
        data = json.loads(_read_text(policies_file))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        warnings.append(f"cannot read policies file {policies_file.name}: {exc}")
        return None
    for item in data if isinstance(data, list) else []:
        if isinstance(item, dict) and item.get("policy_id") == policy_id:
            return _policy_from_dict(item, warnings)
    warnings.append(f"policy {policy_id} not found in {policies_file.name}")
    return None


def _attachment(
    item: Any, base_dir: Path, errors: list[StageError], warnings: list[str]
) -> Attachment | None:
    if isinstance(item, str):
        rel, declared = item, None
    elif isinstance(item, dict) and isinstance(item.get("path"), str):
        rel, declared = item["path"], item.get("type")
    else:
        warnings.append(f"ignored malformed attachment entry: {item!r}")
        return None

    path = (base_dir / rel).resolve()
    kind = infer_kind(path, declared if isinstance(declared, str) else None)
    if not path.is_file():
        warnings.append(f"attachment missing: {rel}")
        return Attachment(kind=kind, path=path, exists=False, readable=False, issue="missing")
    if kind == "unknown":
        detail = f"unsupported file type '{path.suffix}'"
        errors.append(StageError(state=ErrorState.INVALID_INPUT, detail=f"{rel}: {detail}", source=rel))
        return Attachment(kind=kind, path=path, exists=True, readable=False, issue=detail)
    issue = _check_readable(path)
    if issue:
        errors.append(StageError(state=ErrorState.LOW_QUALITY, detail=f"{rel}: {issue}", source=rel))
    return Attachment(kind=kind, path=path, exists=True, readable=issue is None, issue=issue)


def _check_readable(path: Path) -> str | None:
    """Return a problem description if the file is empty, unreadable or visibly corrupt."""
    try:
        size = path.stat().st_size
        with path.open("rb") as fh:
            head = fh.read(4096)
    except OSError as exc:
        return f"cannot read file: {exc.strerror or exc}"
    if size == 0 or not head.strip():
        return "empty file"
    suffix = path.suffix.lower()
    if suffix in {".jpg", ".jpeg"} and not head.startswith(b"\xff\xd8\xff"):
        return "corrupt JPEG (bad file signature)"
    if suffix == ".png" and not head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "corrupt PNG (bad file signature)"
    if suffix == ".pdf" and b"%PDF-" not in head[:1024]:
        return "corrupt PDF (missing %PDF header)"
    if suffix == ".txt" and b"\x00" in head:
        return "text file contains binary data"
    if suffix == ".svg":
        try:
            ET.parse(path)
        except ET.ParseError as exc:
            return f"corrupt SVG: {exc}"
    return None
