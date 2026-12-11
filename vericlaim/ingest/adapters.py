"""Load the kit's two claim layouts (and our generated splits) into canonical ``ClaimFile`` objects.

A malformed entry never aborts a batch: it becomes a ``ClaimLoadError`` that the orchestrator turns into an
``invalid_input`` decision (docs/DECISIONS.md D-01).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from vericlaim.models import Attachment, ClaimFile, Incident, Policy
from vericlaim.textnorm import normalise_incident_type

from .filetype import inspect_attachment


@dataclass
class ClaimLoadError:
    claim_id: str
    message: str
    raw: Any = None


@dataclass
class LoadedClaim:
    claim: ClaimFile
    notes: dict[str, str] = field(default_factory=dict)  # attachment_id -> detection note


def _guess_declared_type(path: str) -> str | None:
    ext = Path(path).suffix.lower()
    return {".svg": "image", ".png": "image", ".jpg": "image", ".jpeg": "image", ".pdf": "pdf", ".txt": "document"}.get(
        ext
    )


def _attachment_paths(raw: Any) -> list:
    """Attachments must be a list; a bare string would otherwise be iterated character by character."""
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise TypeError(f"attachments must be a list, got {type(raw).__name__}")
    return raw


def _from_synthetic(entry: dict) -> ClaimFile:
    inc = entry["incident"]
    attachments = [
        Attachment(attachment_id=f"att-{i + 1}", path=str(p), declared_type=_guess_declared_type(str(p)))
        for i, p in enumerate(_attachment_paths(entry.get("attachments")))
    ]
    return ClaimFile(
        claim_id=entry["claim_id"],
        policy_id=entry["policy_id"],
        incident=Incident(date=inc["date"], type=normalise_incident_type(inc.get("type", "unknown")),
                          description=inc.get("description", ""), location=inc.get("location")),
        declared_at=entry.get("declared_at"),
        estimated_amount_eur=entry.get("estimated_amount_eur"),
        reported_by=entry.get("reported_by"),
        attachments=attachments,
        source_schema="synthetic_v1",
    )


def _from_sample(entry: dict) -> ClaimFile:
    inc = entry["incident"]
    attachments = [
        Attachment(attachment_id=f"att-{i + 1}", path=a["path"], declared_type=a.get("type"))
        for i, a in enumerate(_attachment_paths(entry.get("attachments")))
    ]
    # sample_v1 has no incident type; its coverage field names the guarantee ('dommages collision').
    raw_type = inc.get("type") or entry.get("policy", {}).get("coverage", "unknown")
    return ClaimFile(
        claim_id=entry["claim_id"],
        policy_id=entry["policy"]["policy_id"],
        incident=Incident(date=inc["date"], type=normalise_incident_type(raw_type),
                          description=inc.get("description", ""), location=inc.get("location")),
        declared_at=entry.get("declared_at"),
        estimated_amount_eur=inc.get("estimated_amount_eur"),
        attachments=attachments,
        source_schema="sample_v1",
    )


def parse_entry(entry: Any, index: int) -> ClaimFile | ClaimLoadError:
    claim_id = entry.get("claim_id") if isinstance(entry, dict) else None
    claim_id = claim_id or f"UNKNOWN-{index + 1:03d}"
    if not isinstance(entry, dict):
        return ClaimLoadError(claim_id, "claim entry is not a JSON object", entry)
    try:
        if isinstance(entry.get("policy"), dict):
            return _from_sample(entry)
        return _from_synthetic(entry)
    except KeyError as exc:
        return ClaimLoadError(claim_id, f"missing required field {exc}", entry)
    except (ValidationError, TypeError, ValueError) as exc:
        first = exc.errors()[0] if isinstance(exc, ValidationError) else None
        msg = f"invalid field {'/'.join(map(str, first['loc']))}: {first['msg']}" if first else str(exc)
        return ClaimLoadError(claim_id, msg, entry)


def load_claims(claims_path: str | Path) -> list[LoadedClaim | ClaimLoadError]:
    """Load a claims file (list = synthetic layout, object = sample layout) and inspect attachments."""
    claims_path = Path(claims_path)
    try:
        raw = json.loads(claims_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [ClaimLoadError(f"FILE-{claims_path.stem}", f"cannot read claims file: {exc}")]
    entries = raw if isinstance(raw, list) else [raw]
    out: list[LoadedClaim | ClaimLoadError] = []
    for i, entry in enumerate(entries):
        parsed = parse_entry(entry, i)
        if isinstance(parsed, ClaimLoadError):
            out.append(parsed)
            continue
        notes, atts = {}, []
        for att in parsed.attachments:
            checked, note = inspect_attachment(att, claims_path.parent)
            atts.append(checked)
            notes[att.attachment_id] = note
        claim = parsed.model_copy(update={"attachments": atts, "source_path": str(claims_path.resolve())})
        out.append(LoadedClaim(claim, notes))
    return out


def load_policies(policies_path: str | Path | None) -> dict[str, Policy]:
    if policies_path is None or not Path(policies_path).is_file():
        return {}
    raw = json.loads(Path(policies_path).read_text(encoding="utf-8"))
    policies = {}
    for entry in raw if isinstance(raw, list) else [raw]:
        try:
            p = Policy(**entry)
            policies[p.policy_id] = p
        except (ValidationError, TypeError):
            continue  # an invalid policy record behaves as "policy not found" for its claims
    return policies


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")
