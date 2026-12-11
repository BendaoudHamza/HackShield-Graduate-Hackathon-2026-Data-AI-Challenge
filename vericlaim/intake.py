"""Claim intake (BUILD_GUIDE S3a): turn either claim format into one ``Claim``.

Two input formats are handled (BUILD_GUIDE 1.1):

* ``data/sample-claim/claim.json``: one object, nested ``policy`` block,
  amount in ``incident.estimated_amount_eur``, attachments as ``{type, path}``.
* ``data/synthetic-dataset/claims.json``: a list, only ``policy_id`` (details
  in ``policies.json``), top-level ``estimated_amount_eur``, attachments as
  path strings.

Rules worth knowing
-------------------
* Every problem found in a claim is collected and raised together in a single
  ``IntakeError`` (``state == invalid_input``), so a caller sees the full list.
* A missing attachment *file* is **not** an error: it is recorded with
  ``exists=False`` (or simply absent from the list, as in ``CLM-SYN-002``) so
  the specialist agents can emit explicit missing-evidence facts.
* An unsupported attachment extension, an absolute attachment path, a bad date,
  a non-positive / non-numeric amount, a missing required field or an unknown
  policy *is* invalid input.
* Attachment type is derived from the file extension only. The ``type`` a claim
  declares (e.g. ``"pdf"`` for a ``.txt`` estimate) is ignored.
* Policy source: if ``policies`` contains the policy id, that registry entry is
  authoritative. Otherwise an embedded ``policy`` block in the claim is used
  (needed for ``sample-claim``, whose ``POL-SYN-001`` is not in
  ``policies.json``). Only when neither exists and a registry was supplied is
  the policy id "unknown". Without a registry the id cannot be checked and
  ``Claim.policy`` stays ``None``.
* The incident description is optional here (missing evidence is a human-review
  matter, clause C-03, not invalid input). Everything else listed above is
  required.
"""

from __future__ import annotations

import datetime as dt
import json
import math
import re
import unicodedata
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

from pydantic import ValidationError

from vericlaim.schemas import Attachment, Claim, Incident, IntakeError, PolicyInfo

__all__ = [
    "DOCUMENT_EXTENSIONS",
    "IMAGE_EXTENSIONS",
    "INCIDENT_TYPES",
    "load_policies",
    "load_raw_claims",
    "validate_claim",
]

IMAGE_EXTENSIONS: frozenset[str] = frozenset({".svg", ".png", ".jpg", ".jpeg"})
DOCUMENT_EXTENSIONS: frozenset[str] = frozenset({".txt", ".pdf"})
INCIDENT_TYPES: tuple[str, ...] = ("collision", "mechanical_failure")

#: Coverage labels seen in claim forms -> canonical codes used in policies.json.
_COVERAGE_ALIASES: dict[str, str] = {
    "dommages collision": "collision_damage",
    "collision": "collision_damage",
    "collision damage": "collision_damage",
    "responsabilite civile": "third_party_liability",
    "vol": "theft",
    "bris de glace": "glass",
}

_ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_MISSING: Any = object()


# --------------------------------------------------------------------------- #
# Loading
# --------------------------------------------------------------------------- #


def _reject_constant(name: str) -> Any:
    raise ValueError(f"non-finite number {name} is not allowed")


def _read_json(path: Path, what: str) -> Any:
    name = Path(path).name
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        raise IntakeError(f"cannot read {what} file {name!r}: {type(exc).__name__}") from exc
    try:
        return json.loads(text, parse_constant=_reject_constant)
    except (ValueError, RecursionError) as exc:
        raise IntakeError(f"{what} file {name!r} is not valid JSON: {exc}") from exc


def load_raw_claims(path: Path) -> list[dict]:
    """Load one claim object or a list of claim objects, without validating them."""
    data = _read_json(path, "claims")
    if isinstance(data, dict):
        return [data]
    if isinstance(data, list):
        if not data:
            raise IntakeError("claims file contains no claims")
        bad = [i for i, item in enumerate(data) if not isinstance(item, dict)]
        if bad:
            raise IntakeError(f"claims file entries at index {bad} are not JSON objects")
        return data
    raise IntakeError("claims file must contain a JSON object or a list of objects")


def load_policies(path: Path) -> dict[str, dict]:
    """Load ``policies.json`` keyed by ``policy_id``."""
    data = _read_json(path, "policies")
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list):
        raise IntakeError("policies file must contain a list of policy objects")
    policies: dict[str, dict] = {}
    for index, entry in enumerate(data):
        if not isinstance(entry, dict):
            raise IntakeError(f"policies entry {index} is not a JSON object")
        policy_id = entry.get("policy_id")
        if not isinstance(policy_id, str) or not policy_id.strip():
            raise IntakeError(f"policies entry {index} has no valid policy_id")
        if policy_id in policies:
            raise IntakeError(f"duplicate policy_id {policy_id!r} in policies file")
        policies[policy_id] = entry
    return policies


# --------------------------------------------------------------------------- #
# Field helpers (each appends to ``problems`` instead of raising)
# --------------------------------------------------------------------------- #


def _parse_date(value: Any, label: str, problems: list[str], *, required: bool) -> dt.date | None:
    if value is None or value is _MISSING:
        if required:
            problems.append(f"{label}: required field missing")
        return None
    if not isinstance(value, str) or not _ISO_DATE.fullmatch(value):
        problems.append(f"{label}: {value!r} is not an ISO date (YYYY-MM-DD)")
        return None
    try:
        return dt.date.fromisoformat(value)
    except ValueError:
        problems.append(f"{label}: {value!r} is not a valid calendar date")
        return None


def _as_number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


def _normalize_coverage(value: Any, label: str, problems: list[str]) -> list[str]:
    if value is None:
        return []
    items = [value] if isinstance(value, str) else value
    if not isinstance(items, list) or not all(isinstance(i, str) and i.strip() for i in items):
        problems.append(f"{label}.coverage: must be a string or a list of strings")
        return []
    result: list[str] = []
    for item in items:
        folded = unicodedata.normalize("NFKD", item).encode("ascii", "ignore").decode().lower().strip()
        folded = re.sub(r"[\s_-]+", " ", folded)
        code = _COVERAGE_ALIASES.get(folded, folded.replace(" ", "_"))
        if code not in result:
            result.append(code)
    return result


def _policy_info(policy_id: str, source: dict, label: str, problems: list[str]) -> PolicyInfo | None:
    before = len(problems)
    effective_from = _parse_date(source.get("effective_from"), f"{label}.effective_from", problems, required=False)
    effective_to = _parse_date(source.get("effective_to"), f"{label}.effective_to", problems, required=False)
    coverage = _normalize_coverage(source.get("coverage"), label, problems)
    deductible: float | None = None
    raw_deductible = source.get("deductible_eur")
    if raw_deductible is not None:
        deductible = _as_number(raw_deductible)
        if deductible is None or deductible < 0:
            problems.append(f"{label}.deductible_eur: {raw_deductible!r} is not a non-negative number")
            deductible = None
    product = source.get("product")
    if product is not None and not isinstance(product, str):
        problems.append(f"{label}.product: must be a string")
        product = None
    if len(problems) > before:
        return None
    try:
        return PolicyInfo(
            policy_id=policy_id,
            product=product,
            effective_from=effective_from,
            effective_to=effective_to,
            coverage=coverage,
            deductible_eur=deductible,
        )
    except ValidationError as exc:
        problems.extend(f"{label}: {err['msg']}" for err in exc.errors())
        return None


def _declared_amount(raw: dict, incident_raw: dict, problems: list[str]) -> float | None:
    """Amount lives at top level (synthetic format) or in the incident (sample format)."""
    found: list[tuple[str, Any]] = []
    for label, container in (("estimated_amount_eur", raw), ("incident.estimated_amount_eur", incident_raw)):
        value = container.get("estimated_amount_eur", _MISSING)
        if value is not _MISSING:
            found.append((label, value))
    if not found:
        problems.append("estimated_amount_eur: required field missing")
        return None
    amounts: list[float] = []
    for label, value in found:
        number = _as_number(value)
        if number is None or number <= 0:
            problems.append(f"{label}: {value!r} is not a positive number")
        else:
            amounts.append(number)
    if len(amounts) == 2 and amounts[0] != amounts[1]:
        problems.append("estimated_amount_eur: top-level and incident amounts disagree")
        return None
    return amounts[0] if len(amounts) == len(found) else None


def _is_absolute_path(path: str) -> bool:
    return (
        path.startswith(("/", "\\", "~"))
        or PurePosixPath(path).is_absolute()
        or PureWindowsPath(path).is_absolute()
    )


def _build_attachment(item: Any, index: int, base_dir: Path, problems: list[str]) -> Attachment | None:
    label = f"attachments[{index}]"
    path = item.get("path") if isinstance(item, dict) else item
    if not isinstance(item, (str, dict)) or not isinstance(path, str) or not path.strip():
        problems.append(f"{label}: must be a path string or an object with a non-empty 'path'")
        return None
    if any(ord(ch) < 32 for ch in path):
        problems.append(f"{label}: path contains control characters")
        return None
    if _is_absolute_path(path):
        problems.append(f"{label}: path must be relative to the claim file's folder")
        return None
    suffix = PurePosixPath(path.replace("\\", "/")).suffix.lower()
    if suffix in IMAGE_EXTENSIONS:
        kind = "image"
    elif suffix in DOCUMENT_EXTENSIONS:
        kind = "document"
    else:
        problems.append(f"{label}: unsupported file type {suffix or '(no extension)'!r} for {path!r}")
        return None
    try:
        exists = (base_dir / path).is_file()
    except (OSError, ValueError):
        exists = False
    return Attachment(type=kind, path=path, exists=exists)


# --------------------------------------------------------------------------- #
# Claim validation
# --------------------------------------------------------------------------- #


def validate_claim(raw: dict, base_dir: Path, policies: dict | None = None) -> Claim:
    """Normalize one raw claim into a ``Claim`` or raise ``IntakeError`` listing every problem."""
    if not isinstance(raw, dict):
        raise IntakeError("claim must be a JSON object")
    base_dir = Path(base_dir)
    problems: list[str] = []

    # Identity
    claim_id = raw.get("claim_id")
    if not isinstance(claim_id, str) or not claim_id.strip():
        problems.append("claim_id: required non-empty string missing")
        claim_id = None
    domain = raw.get("domain")
    if domain is not None and domain != "auto":
        problems.append(f"domain: {domain!r} is not supported (only 'auto')")

    # Incident
    incident_raw = raw.get("incident")
    if not isinstance(incident_raw, dict):
        problems.append("incident: required object missing")
        incident_raw = {}
    incident_date = _parse_date(incident_raw.get("date"), "incident.date", problems, required=True)
    description = incident_raw.get("description")
    if description is None:
        description = ""
    elif not isinstance(description, str):
        problems.append("incident.description: must be a string")
        description = ""
    incident_type = incident_raw.get("type")
    if incident_type is not None and incident_type not in INCIDENT_TYPES:
        problems.append(f"incident.type: {incident_type!r} is not one of {list(INCIDENT_TYPES)}")
        incident_type = None

    # Amount and declaration time
    amount = _declared_amount(raw, incident_raw, problems)
    declared_at: dt.datetime | None = None
    if raw.get("declared_at") is not None:
        try:
            declared_at = dt.datetime.fromisoformat(str(raw["declared_at"]))
        except ValueError:
            problems.append(f"declared_at: {raw['declared_at']!r} is not an ISO datetime")

    # Policy
    embedded = raw.get("policy")
    if embedded is not None and not isinstance(embedded, dict):
        problems.append("policy: must be an object")
        embedded = None
    declared_ids: list[str] = []
    id_error = False
    for label, value in (("policy_id", raw.get("policy_id")),
                         ("policy.policy_id", embedded.get("policy_id") if embedded else None)):
        if value is None:
            continue
        if isinstance(value, str) and value.strip():
            declared_ids.append(value)
        else:
            problems.append(f"{label}: must be a non-empty string")
            id_error = True
    policy_id: str | None = declared_ids[0] if declared_ids else None
    if len(set(declared_ids)) > 1:
        problems.append("policy_id: top-level and policy.policy_id disagree")
        policy_id = None
    elif not declared_ids and not id_error:
        problems.append("policy_id: required field missing")

    policy: PolicyInfo | None = None
    if policy_id is not None:
        if policies is not None and policy_id in policies:
            policy = _policy_info(policy_id, policies[policy_id], "policy registry entry", problems)
        elif embedded is not None:
            policy = _policy_info(policy_id, embedded, "policy", problems)
        elif policies is not None:
            problems.append(f"policy_id: unknown policy {policy_id!r}")

    if incident_type is None and policy is not None and "collision_damage" in policy.coverage:
        incident_type = "collision"  # sample format: inferred from the policy coverage

    # Attachments
    raw_attachments = raw.get("attachments")
    if raw_attachments is None:
        raw_attachments = []
    attachments: list[Attachment] = []
    if not isinstance(raw_attachments, list):
        problems.append("attachments: must be a list")
    else:
        for index, item in enumerate(raw_attachments):
            attachment = _build_attachment(item, index, base_dir, problems)
            if attachment is not None:
                attachments.append(attachment)

    if problems:
        raise IntakeError(problems)

    try:
        return Claim(
            claim_id=claim_id,
            policy_id=policy_id,
            incident=Incident(date=incident_date, type=incident_type, description=description),
            declared_amount_eur=amount,
            attachments=attachments,
            policy=policy,
            declared_at=declared_at,
        )
    except ValidationError as exc:  # defensive: should be unreachable after the checks above
        raise IntakeError([f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()]) from exc