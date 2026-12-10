"""Intake validation for auto insurance claims.

Structural validity is enforced by the Pydantic models below. Business verdicts
are assigned by ``validate_claim_entry``::

    valid          -> continue       (not terminal, goes to extraction)
    incomplete     -> human_review   (terminal, missing evidence per Clause C-03)
    contradictory  -> fraud_review   (terminal, form-visible contradiction)
    invalid_input  -> rejected       (terminal, malformed dossier)

Every call appends exactly one JSON line to
``data/validation_logs/claim_logs.jsonl``. The line carries the verdict, route,
reason codes and a correlation id, but never the raw payload, the parsed claim
or attachment path values.

The module is framework-agnostic: the FastAPI gateway calls it, it does not
depend on FastAPI. A bad payload never raises; only a failed log write raises
``LogWriteError`` so the gateway can fail closed.

Known limits: file contents are not inspected here, so a missing repair estimate
is not detectable at this stage; it is detected by the consistency agent and
joined back through ``validation_id``. Only form-visible contradictions produce
``contradictory``, and no fraud score is produced by validation.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import threading
import uuid
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Annotated, Any, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    TypeAdapter,
    ValidationError,
    model_validator,
)
from pydantic_core import PydanticCustomError

# ---------------------------------------------------------------------------
# Verdicts, routes and constants
# ---------------------------------------------------------------------------

SCHEMA_VERSION = 1

Verdict = Literal["valid", "incomplete", "contradictory", "invalid_input"]
Route = Literal["continue", "human_review", "fraud_review", "rejected"]

ROUTE_BY_VERDICT: dict[Verdict, Route] = {
    "valid": "continue",
    "incomplete": "human_review",
    "contradictory": "fraud_review",
    "invalid_input": "rejected",
}

REASON_NO_ATTACHMENTS = "no_attachments"
REASON_INCIDENT_AFTER_DECLARATION = "incident_after_declaration"
REASON_INVALID_JSON = "invalid_json"

ALLOWED_EXTENSIONS = {
    "image": {".svg", ".png", ".jpg", ".jpeg", ".webp"},
    "pdf": {".pdf", ".txt"},
    "audio": {".wav", ".mp3", ".m4a", ".ogg"},
}

NonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
ClaimId = Annotated[str, StringConstraints(pattern=r"^CLM-[A-Z0-9-]+-[A-Za-z0-9]+$")]
PolicyId = Annotated[str, StringConstraints(pattern=r"^POL-[A-Z0-9-]+-[A-Za-z0-9]+$")]

# validation.py -> package/ -> src/ -> project root
PROJECT_ROOT = Path(__file__).resolve().parents[2]
LOG_PATH = PROJECT_ROOT / "data" / "validation_logs" / "claim_logs.jsonl"

_LOG_LOCK = threading.Lock()
_CLAIM_ID_ADAPTER = TypeAdapter(ClaimId)


class LogWriteError(RuntimeError):
    """Raised when the audit log line cannot be persisted."""


# ---------------------------------------------------------------------------
# Claim models (structural validity only)
# ---------------------------------------------------------------------------


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Incident(_StrictModel):
    date: dt.date
    location: NonEmptyStr
    description: NonEmptyStr
    estimated_amount_eur: Decimal = Field(gt=0, max_digits=10, decimal_places=2)


class Policy(_StrictModel):
    policy_id: PolicyId
    coverage: NonEmptyStr
    deductible_eur: Decimal = Field(ge=0, max_digits=10, decimal_places=2)


class Attachment(_StrictModel):
    type: Literal["image", "pdf", "audio"]
    path: NonEmptyStr

    @model_validator(mode="after")
    def _check_path(self) -> "Attachment":
        posix, win = PurePosixPath(self.path), PureWindowsPath(self.path)
        # win.root also rejects "\\dir\\file", which has no drive letter
        if posix.is_absolute() or win.root or win.drive:
            raise PydanticCustomError(
                "unsafe_attachment_path",
                "attachment path must be relative",
            )
        if ".." in posix.parts or ".." in win.parts:
            raise PydanticCustomError(
                "unsafe_attachment_path",
                "attachment path must not contain '..'",
            )
        ext = posix.suffix.lower()
        if ext not in ALLOWED_EXTENSIONS[self.type]:
            raise PydanticCustomError(
                "unsupported_extension",
                "extension {ext} is not supported for type {attachment_type} "
                "(expected one of: {allowed})",
                {
                    "ext": repr(ext or "(none)"),
                    "attachment_type": self.type,
                    "allowed": ", ".join(sorted(ALLOWED_EXTENSIONS[self.type])),
                },
            )
        return self


class Claim(_StrictModel):
    claim_id: ClaimId
    domain: Literal["auto"]
    declared_at: AwareDatetime
    incident: Incident
    policy: Policy
    attachments: list[Attachment]

    @model_validator(mode="after")
    def _check_duplicate_attachments(self) -> "Claim":
        paths = [attachment.path for attachment in self.attachments]
        if len(paths) != len(set(paths)):
            raise PydanticCustomError(
                "duplicate_attachment",
                "duplicate attachment paths are not allowed",
            )
        return self


# ---------------------------------------------------------------------------
# Validation record
# ---------------------------------------------------------------------------


class ValidationIssue(BaseModel):
    field: str
    code: str
    message: str


class ClaimRecord(BaseModel):
    """Outcome of the validation step, designed for decision-maker reviews."""

    validation_id: str
    schema_version: int = SCHEMA_VERSION
    received_at: dt.datetime
    step: Literal["validation"] = "validation"
    claim_id: str | None
    claim_id_trusted: bool
    payload_sha256: str
    verdict: Verdict
    route: Route
    terminal: bool
    reason_codes: list[str] = Field(default_factory=list)
    errors: list[ValidationIssue] = Field(default_factory=list)
    raw_payload: Any = Field(default=None, exclude=True)
    claim: Claim | None = Field(default=None, exclude=True)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _raw_claim_id(payload: Any) -> str | None:
    if isinstance(payload, dict):
        value = payload.get("claim_id")
        if isinstance(value, str):
            return value
    return None


def _is_trusted_claim_id(claim_id: str | None) -> bool:
    if claim_id is None:
        return False
    try:
        _CLAIM_ID_ADAPTER.validate_python(claim_id)
    except ValidationError:
        return False
    return True


def _payload_sha256(payload: Any) -> str:
    try:
        canonical = json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            default=str,
        )
    except (TypeError, ValueError):
        canonical = repr(payload)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _unique_codes(errors: list[ValidationIssue]) -> list[str]:
    seen: set[str] = set()
    codes: list[str] = []
    for issue in errors:
        if issue.code not in seen:
            seen.add(issue.code)
            codes.append(issue.code)
    return codes


def _make_record(
    *,
    received_at: dt.datetime,
    claim_id: str | None,
    claim_id_trusted: bool,
    payload_sha256: str,
    verdict: Verdict,
    errors: list[ValidationIssue],
    raw_payload: Any,
    claim: Claim | None,
) -> ClaimRecord:
    route = ROUTE_BY_VERDICT[verdict]
    return ClaimRecord(
        validation_id=uuid.uuid4().hex,
        schema_version=SCHEMA_VERSION,
        received_at=received_at,
        claim_id=claim_id,
        claim_id_trusted=claim_id_trusted,
        payload_sha256=payload_sha256,
        verdict=verdict,
        route=route,
        terminal=route != "continue",
        reason_codes=_unique_codes(errors),
        errors=errors,
        raw_payload=raw_payload,
        claim=claim,
    )


def _write_log(record: ClaimRecord) -> None:
    """Append one JSON object per line.

    The raw payload, the parsed claim and attachment path values are deliberately
    left out: the log must stay free of claim data.
    """
    entry = {
        "schema_version": record.schema_version,
        "step": record.step,
        "validation_id": record.validation_id,
        "received_at": record.received_at.isoformat(),
        "claim_id": record.claim_id,
        "claim_id_trusted": record.claim_id_trusted,
        "payload_sha256": record.payload_sha256,
        "verdict": record.verdict,
        "route": record.route,
        "terminal": record.terminal,
        "reason_codes": list(record.reason_codes),
        "errors": [issue.model_dump() for issue in record.errors],
    }
    try:
        with _LOG_LOCK:
            LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
            with LOG_PATH.open("a", encoding="utf-8") as log_file:
                log_file.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError as exc:
        raise LogWriteError(
            f"could not append validation log entry to {LOG_PATH}: {exc}"
        ) from exc


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def validate_claim_entry(raw_payload: Any) -> ClaimRecord:
    received_at = _utcnow()
    claim_id = _raw_claim_id(raw_payload)
    claim_id_trusted = _is_trusted_claim_id(claim_id)
    payload_sha256 = _payload_sha256(raw_payload)

    try:
        claim = Claim.model_validate(raw_payload)
    except ValidationError as exc:
        issues = [
            ValidationIssue(
                field=".".join(map(str, err["loc"])),
                code=err["type"],
                message=err["msg"],
            )
            for err in exc.errors(
                include_url=False, include_context=False, include_input=False
            )
        ]
        record = _make_record(
            received_at=received_at,
            claim_id=claim_id,
            claim_id_trusted=claim_id_trusted,
            payload_sha256=payload_sha256,
            verdict="invalid_input",
            errors=issues,
            raw_payload=raw_payload,
            claim=None,
        )
    else:
        claim_id = claim.claim_id
        claim_id_trusted = True
        if not claim.attachments:
            issues = [
                ValidationIssue(
                    field="attachments",
                    code=REASON_NO_ATTACHMENTS,
                    message="at least one attachment is required",
                )
            ]
            record = _make_record(
                received_at=received_at,
                claim_id=claim_id,
                claim_id_trusted=claim_id_trusted,
                payload_sha256=payload_sha256,
                verdict="incomplete",
                errors=issues,
                raw_payload=raw_payload,
                claim=claim,
            )
        elif claim.incident.date > claim.declared_at.astimezone(dt.timezone.utc).date():
            issues = [
                ValidationIssue(
                    field="incident.date",
                    code=REASON_INCIDENT_AFTER_DECLARATION,
                    message="incident date is later than the declaration date",
                )
            ]
            record = _make_record(
                received_at=received_at,
                claim_id=claim_id,
                claim_id_trusted=claim_id_trusted,
                payload_sha256=payload_sha256,
                verdict="contradictory",
                errors=issues,
                raw_payload=raw_payload,
                claim=claim,
            )
        else:
            record = _make_record(
                received_at=received_at,
                claim_id=claim_id,
                claim_id_trusted=claim_id_trusted,
                payload_sha256=payload_sha256,
                verdict="valid",
                errors=[],
                raw_payload=raw_payload,
                claim=claim,
            )

    _write_log(record)
    return record


def log_unparseable(raw_body: bytes) -> ClaimRecord:
    """Log a request body that could not be decoded as JSON.

    Called by the API gateway on ``json.JSONDecodeError`` so malformed requests
    are rejected *and* remain observable, as required by the project brief.
    """
    record = _make_record(
        received_at=_utcnow(),
        claim_id=None,
        claim_id_trusted=False,
        payload_sha256=hashlib.sha256(bytes(raw_body)).hexdigest(),
        verdict="invalid_input",
        errors=[
            ValidationIssue(
                field="",
                code=REASON_INVALID_JSON,
                message="request body is not valid JSON",
            )
        ],
        raw_payload=None,
        claim=None,
    )
    _write_log(record)
    return record


def iter_log_entries(path: Path | str | None = None) -> Iterator[dict[str, Any]]:
    """Yield log entries, tolerating unversioned legacy lines (schema v0)."""
    target = LOG_PATH if path is None else Path(path)
    try:
        text = target.read_text(encoding="utf-8")
    except FileNotFoundError:
        return
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        entry = json.loads(line)
        entry.setdefault("schema_version", 0)
        yield entry


__all__ = [
    "Attachment",
    "Claim",
    "ClaimRecord",
    "Incident",
    "LogWriteError",
    "Policy",
    "ROUTE_BY_VERDICT",
    "Route",
    "SCHEMA_VERSION",
    "ValidationIssue",
    "Verdict",
    "iter_log_entries",
    "log_unparseable",
    "validate_claim_entry",
]
