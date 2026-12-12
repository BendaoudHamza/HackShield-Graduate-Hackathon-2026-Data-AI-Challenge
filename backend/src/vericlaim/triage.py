"""What a person should look at in a claim, in plain words: the weak evidence, listed whatever the decision is.

The arbiter decides from the EvidenceStore; triage does not change that decision. It only makes sure the
handler sees, on the list and on the claim page, why the evidence is weak: a one-word description, no place, a
rejected photo, a document nothing could be read from, an amount nothing backs. A claim with no flag is clean.

Each flag has a stable `code` (for tests and filters), a `message` for the handler, and a `level`:
"problem" (the evidence cannot be trusted as it is) or "check" (worth a look).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Literal

from pydantic import BaseModel

from vericlaim.intake import DOCUMENT_SLOTS

MIN_DESCRIPTION = 30  # characters; below this a written description says too little
PHOTO_SLOTS = ("damage_closeup", "whole_car", "number_plate")
VOICE_SLOT = "voice_statement"
KEY_DOCUMENT_FIELDS = {"total": "total", "date": "date", "issuer": "issuer"}
AMOUNT_TOLERANCE = 1.2  # a claimed amount up to 20 % above the estimate total is "backed"

SLOT_LABEL = {
    "damage_closeup": "damage close-up", "whole_car": "whole-car photo", "number_plate": "number-plate photo",
    "repair_estimate": "repair estimate", "constat": "accident report (constat)", "garage_invoice": "garage invoice",
    "voice_statement": "voice statement",
}
MISSING_LABEL = {"damage_photo": "photo of the damage", "repair_estimate": "repair estimate"}


class Flag(BaseModel):
    """One thing to look at."""

    code: str
    message: str
    level: Literal["problem", "check"] = "problem"


@dataclass(frozen=True)
class FileFacts:
    """What triage needs to know about one file of a claim."""

    path: str
    detected_type: str | None
    quality: str | None
    note: str | None


@dataclass(frozen=True)
class DocumentFacts:
    """What was read in one document (a document_extractions row)."""

    path: str
    status: str
    total: float | None
    date_found: bool
    issuer: str | None


def slot_of(path: str) -> str | None:
    """The portal slot a file was sent in, from its name (damage_closeup.jpg -> damage_closeup); None for the
    dataset's own files, which have free names.
    """
    stem = PurePosixPath(path).stem
    for slot in (*PHOTO_SLOTS, *DOCUMENT_SLOTS, VOICE_SLOT):
        if stem == slot or stem.startswith(f"{slot}_") or stem.startswith(f"{slot}-"):
            return slot
    return None


def group_of(path: str, detected_type: str | None) -> Literal["photo", "document", "voice", "other"]:
    """Where a file belongs on the claim page. The slot decides: a phone photo sent as a repair estimate is a
    document, never a photo of the car. Without a slot, the detected type decides.
    """
    slot = slot_of(path)
    if slot in PHOTO_SLOTS:
        return "photo"
    if slot in DOCUMENT_SLOTS:
        return "document"
    if slot == VOICE_SLOT or detected_type == "audio":
        return "voice"
    if detected_type in ("photo", "svg"):
        return "photo"
    if detected_type in ("pdf", "text"):
        return "document"
    return "other"


def _label(path: str) -> str:
    slot = slot_of(path)
    return SLOT_LABEL.get(slot, PurePosixPath(path).name) if slot else PurePosixPath(path).name


def missing_fields(doc: DocumentFacts) -> list[str]:
    """The key fields (total, date, issuer) that could not be read in a document."""
    found = {"total": doc.total is not None, "date": doc.date_found, "issuer": bool(doc.issuer)}
    return [name for name, ok in found.items() if not ok]


def _description_flags(description: str | None, has_voice: bool) -> list[Flag]:
    text = (description or "").strip()
    if has_voice or len(text) >= MIN_DESCRIPTION:
        return []
    if not text:
        return [Flag(code="description_missing", message="No description of what happened")]
    return [Flag(code="description_short",
                 message=f"Description too short ({len(text)} character{'s' if len(text) != 1 else ''})")]


def _file_flags(files: Sequence[FileFacts]) -> list[Flag]:
    flags: list[Flag] = []
    for f in files:
        if f.quality == "low":
            kind = "Photo" if group_of(f.path, f.detected_type) == "photo" else "File"
            note = f" ({f.note.rstrip('.')})" if f.note else ""
            flags.append(Flag(code="file_rejected", message=f"{kind} rejected: {_label(f.path)}{note}"))
    return flags


def _document_flags(documents: Sequence[DocumentFacts]) -> list[Flag]:
    flags: list[Flag] = []
    for d in documents:
        if d.status != "ok":
            flags.append(Flag(code="document_unreadable", message=f"Could not read the {_label(d.path)}"))
            continue
        missing = missing_fields(d)
        if len(missing) == len(KEY_DOCUMENT_FIELDS):
            flags.append(Flag(code="document_unreadable", message=f"Nothing could be read in the {_label(d.path)}"))
        elif missing:
            flags.append(Flag(code="document_fields_missing", level="check",
                              message=f"{_label(d.path).capitalize()}: no {', no '.join(missing)} found"))
    return flags


def _amount_flags(claimed: float | None, documents: Sequence[DocumentFacts],
                  checked_totals: Iterable[float]) -> list[Flag]:
    """The amount claimed must be backed by a total read in an estimate or invoice (by the model or the rules)."""
    if not claimed or claimed <= 0:
        return []
    totals = [d.total for d in documents if d.status == "ok" and d.total] + [t for t in checked_totals if t]
    if not totals:
        return [Flag(code="amount_not_backed",
                     message=f"Amount claimed ({claimed:,.0f} EUR) is not backed by an estimate")]
    best = max(totals)
    if claimed > best * AMOUNT_TOLERANCE:
        return [Flag(code="amount_above_estimate",
                     message=f"Amount claimed is {claimed / best:.1f} times the estimate ({best:,.0f} EUR)")]
    return []


def triage(*, description: str | None, location: str | None, claimed: float | None,
           missing_documents: Sequence[str], validation_errors: Sequence[dict], error_state: str | None,
           files: Sequence[FileFacts], documents: Sequence[DocumentFacts], checked_totals: Iterable[float] = (),
           failed_agents: Sequence[str] = ()) -> list[Flag]:
    """Every flag of a claim, the most serious first. `checked_totals` are the totals read when the files were
    checked on arrival (before the document model ran), so an amount is backed as soon as the claim is sent.
    """
    has_voice = any(group_of(f.path, f.detected_type) == "voice" for f in files)
    flags: list[Flag] = []
    if error_state:
        flags.append(Flag(code="invalid_input", message=f"Invalid input: {error_state.replace('_', ' ')}"))
    flags += [Flag(code="validation", message=str(v.get("message", v))) for v in validation_errors]
    flags += [Flag(code="missing_document", message=f"No {MISSING_LABEL.get(m, m.replace('_', ' '))}")
              for m in missing_documents]
    flags += _description_flags(description, has_voice)
    if not (location or "").strip():
        flags.append(Flag(code="place_missing", message="No place given"))
    flags += _file_flags(files)
    flags += _document_flags(documents)
    flags += _amount_flags(claimed, documents, checked_totals)
    flags += [Flag(code="agent_failed", level="check", message=f"{a} failed, try reading it again")
              for a in failed_agents]
    seen: set[str] = set()
    unique = [f for f in flags if not (f.message in seen or seen.add(f.message))]
    return sorted(unique, key=lambda f: f.level != "problem")
