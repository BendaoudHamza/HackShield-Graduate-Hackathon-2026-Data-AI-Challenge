"""Document agent: extracts repair-estimate fields from .txt and .pdf attachments."""

import re
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from vericlaim.agents.base import Agent, AgentOutcome, slugify
from vericlaim.lexicon import ZONE_TERMS, damage_category, find_terms
from vericlaim.models import Attachment, ClaimInput, ErrorState, Evidence, StageError

_FLAGS = re.IGNORECASE | re.MULTILINE
REFERENCE_RE = re.compile(
    r"^[ \t]*(?P<label>r[ée]f[ée]rence|ref\.?|devis\s*n[°o]?)[ \t]*[:#][ \t]*(?P<value>[A-Za-z0-9][\w/.-]*)",
    _FLAGS,
)
ZONE_RE = re.compile(r"^[ \t]*(?P<label>zones?|damaged area)[ \t]*:[ \t]*(?P<value>\S.*?)[ \t]*$", _FLAGS)
AMOUNT_RE = re.compile(
    r"^[ \t]*(?P<label>montant\s+total(?:\s+t\.?t\.?c\.?)?|total(?:\s+t\.?t\.?c\.?)?|total\s+amount)"
    r"[ \t]*:[ \t]*(?P<value>\d[\d .,  ]*?)[ \t]*(?:eur(?:os?)?\b|€)",
    _FLAGS,
)
DATE_RE = re.compile(
    r"^[ \t]*(?P<label>date\s+du\s+devis|estimate\s+date|date)[ \t]*:[ \t]*"
    r"(?P<value>\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4})",
    _FLAGS,
)


class DocumentReadError(Exception):
    """The document exists but its text could not be read."""


@dataclass
class _Field:
    label: str
    value: str


def read_document_text(path: Path) -> str:
    """Return the text of a .txt (UTF-8, Latin-1 fallback) or .pdf (pypdf text layer)."""
    if path.suffix.lower() == ".pdf":
        try:
            from pypdf import PdfReader

            reader = PdfReader(str(path))
            return "\n".join(page.extract_text() or "" for page in reader.pages)
        except Exception as exc:  # pypdf raises many error types on damaged files
            raise DocumentReadError(f"cannot read PDF: {exc}") from exc
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise DocumentReadError(f"cannot read file: {exc}") from exc
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


def parse_amount(raw: str) -> float | None:
    """Parse '1850', '1 850,00', '1.850,00' or '1,850.00' into a float."""
    s = re.sub(r"[\s  ]", "", raw).strip(".,")
    if "," in s and "." in s:
        dec = "," if s.rfind(",") > s.rfind(".") else "."
        s = s.replace("." if dec == "," else ",", "").replace(dec, ".")
    elif "," in s:
        tail = s.rpartition(",")[2]
        s = s.replace(",", ".") if s.count(",") == 1 and len(tail) in (1, 2) else s.replace(",", "")
    elif "." in s:
        tail = s.rpartition(".")[2]
        if s.count(".") > 1 or len(tail) == 3:
            s = s.replace(".", "")
    try:
        return float(s)
    except ValueError:
        return None


def parse_doc_date(raw: str) -> date | None:
    """Parse an ISO (YYYY-MM-DD) or French (DD/MM/YYYY) date."""
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


def _find(pattern: re.Pattern[str], text: str) -> _Field | None:
    m = pattern.search(text)
    return _Field(label=m.group("label").strip(), value=m.group("value").strip()) if m else None


def _unusable(name: str, issue: str) -> list[StageError]:
    """An unusable document is low quality, and none of its estimate fields can be extracted."""
    return [
        StageError(state=ErrorState.LOW_QUALITY, detail=f"{name}: {issue}", source=name),
        StageError(
            state=ErrorState.EXTRACTION_FAILED,
            detail=f"{name}: estimate fields could not be extracted",
            source=name,
        ),
    ]


class DocumentAgent(Agent):
    """Reads document attachments (repair estimates) and extracts key fields."""

    name = "document"

    def _run(self, claim: ClaimInput) -> AgentOutcome:
        docs = [a for a in claim.attachments if a.kind == "document"]
        if not docs:
            return AgentOutcome(status="skipped", detail="no document attachment")
        evidences: list[Evidence] = []
        errors: list[StageError] = []
        notes: list[str] = []
        for index, att in enumerate(docs):
            prefix = "ev-pdf" if index == 0 else f"ev-pdf-{slugify(att.path.stem)}"
            evs, errs, note = self._extract(att, prefix)
            evidences.extend(evs)
            errors.extend(errs)
            notes.append(note)
        status = "failed" if errors else "ok"
        return AgentOutcome(evidences=evidences, status=status, detail="; ".join(notes), errors=errors)

    def _extract(self, att: Attachment, prefix: str) -> tuple[list[Evidence], list[StageError], str]:
        name = att.path.name
        if not att.exists:
            err = StageError(
                state=ErrorState.INVALID_INPUT, detail=f"{name}: attachment missing", source=name
            )
            return [], [err], f"{name}: missing"
        if not att.readable:
            return [], _unusable(name, str(att.issue)), f"{name}: unreadable ({att.issue})"
        try:
            text = read_document_text(att.path)
        except DocumentReadError as exc:
            return [], _unusable(name, str(exc)), f"{name}: unreadable"
        if not text.strip():
            err = StageError(state=ErrorState.EXTRACTION_FAILED, detail=f"{name}: no text layer", source=name)
            return [], [err], f"{name}: no text"

        fmt = att.path.suffix.lower().lstrip(".")
        base_conf = 0.99 if fmt == "txt" else 0.95
        evs: list[Evidence] = []
        common = {"document": name, "format": fmt}

        amount_field = _find(AMOUNT_RE, text)
        amount = parse_amount(amount_field.value) if amount_field else None
        if amount_field and amount is not None:
            ttc = "TTC" in amount_field.label.upper()
            vat = " incl. VAT" if ttc else ""
            evs.append(
                Evidence(
                    evidence_id=f"{prefix}-estimate-amount",
                    source_type="pdf",
                    source_ref=f"{name}#{amount_field.label}",
                    claim=f"The repair estimate states a total of {amount:g} EUR{vat}.",
                    confidence=base_conf,
                    attributes={
                        **common,
                        "amount_eur": amount,
                        "estimate_amount_eur": amount,
                        "includes_vat": ttc,
                    },
                )
            )
        date_field = _find(DATE_RE, text)
        doc_date = parse_doc_date(date_field.value) if date_field else None
        if date_field and doc_date is not None:
            evs.append(
                Evidence(
                    evidence_id=f"{prefix}-estimate-date",
                    source_type="pdf",
                    source_ref=f"{name}#{date_field.label}",
                    claim=f"The repair estimate is dated {doc_date.isoformat()}.",
                    confidence=base_conf - 0.01,
                    attributes={**common, "estimate_date": doc_date.isoformat()},
                )
            )
        zone_field = _find(ZONE_RE, text)
        if zone_field:
            zone_tags = find_terms(zone_field.value, ZONE_TERMS)[0]
            evs.append(
                Evidence(
                    evidence_id=f"{prefix}-estimate-zone",
                    source_type="pdf",
                    source_ref=f"{name}#{zone_field.label}",
                    claim=f"The repair estimate covers the zone: {zone_field.value}.",
                    confidence=base_conf - 0.04,
                    attributes={
                        **common,
                        "zone": zone_field.value,
                        "estimate_zone": zone_field.value,
                        "zone_tags": zone_tags,
                        "damage_category": damage_category(zone_tags),
                    },
                )
            )
        ref_field = _find(REFERENCE_RE, text)
        if ref_field:
            evs.append(
                Evidence(
                    evidence_id=f"{prefix}-estimate-reference",
                    source_type="pdf",
                    source_ref=f"{name}#{ref_field.label}",
                    claim=f"The repair estimate reference is {ref_field.value}.",
                    confidence=base_conf - 0.01,
                    attributes={**common, "reference": ref_field.value},
                )
            )
        if amount is None:
            err = StageError(
                state=ErrorState.EXTRACTION_FAILED, detail=f"{name}: no total amount found", source=name
            )
            return evs, [err], f"{name}: amount not extracted ({len(evs)} other fields)"
        return evs, [], f"{name}: {len(evs)} fields extracted"
