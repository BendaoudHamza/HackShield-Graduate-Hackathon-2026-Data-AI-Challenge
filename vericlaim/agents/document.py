"""Document agent: extracts repair-estimate fields from .txt and .pdf attachments.

Amount: the line with the most specific total label (net a payer > total TTC > grand total >
amount due > montant total / total amount > a regler > total), pre-tax and subtotal lines
excluded, then the last amount on that line (1850, 1 850, 1.850,00, 1,850.00, EUR 1 850,00,
1850 EUR). Date: a date on a line labelled "date", otherwise the only date in the document
(ISO, dd/mm/yyyy, "18 novembre 2026", "21 Nov 2026"). When nothing reliable is found the
field is left out and a missing amount is reported as extraction_failed: never a guess.
"""

import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from vericlaim.agents.base import Agent, AgentOutcome, slugify
from vericlaim.lexicon import ZONE_TERMS, damage_category, find_terms, normalize_text
from vericlaim.models import Attachment, ClaimInput, ErrorState, Evidence, StageError

_FLAGS = re.IGNORECASE | re.MULTILINE
REFERENCE_RE = re.compile(
    r"^[ \t]*(?P<label>r[ée]f[ée]rence|ref\.?|devis\s*n[°o]?)[ \t]*[:#][ \t]*(?P<value>[A-Za-z0-9][\w/.-]*)",
    _FLAGS,
)
ZONE_RE = re.compile(r"^[ \t]*(?P<label>zones?|damaged area)[ \t]*:[ \t]*(?P<value>\S.*?)[ \t]*$", _FLAGS)
# Total labels, most specific first (matched on accent-stripped lowercase lines). A line that is
# a subtotal or a pre-tax total is never used as the estimate total.
TOTAL_LABELS: list[re.Pattern[str]] = [
    re.compile(r"\bnet a payer\b"),
    re.compile(r"\b(?:montant )?total t\.?t\.?c\b"),
    re.compile(r"\bgrand total\b"),
    re.compile(r"\b(?:amount|total|balance) due\b"),
    re.compile(r"\b(?:montant total|total amount|total a payer)\b"),
    re.compile(r"\b(?:a regler|reste a payer)\b"),
    re.compile(r"\btotal\b"),
]
EXCLUDED_TOTAL = re.compile(r"\b(?:sous total|subtotal|total h\.?t\b|hors tax)")
AMOUNT_TOKEN = re.compile(
    r"(?<![\d.,])(\d{1,3}(?:[ \u00a0\u202f.,]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?)(?![\d%])"
)
MONTHS = {
    **dict.fromkeys(("janvier", "janv", "january", "jan"), 1),
    **dict.fromkeys(("fevrier", "fevr", "fev", "february", "feb"), 2),
    **dict.fromkeys(("mars", "march", "mar"), 3),
    **dict.fromkeys(("avril", "avr", "april", "apr"), 4),
    **dict.fromkeys(("mai", "may"), 5),
    **dict.fromkeys(("juin", "june", "jun"), 6),
    **dict.fromkeys(("juillet", "juil", "july", "jul"), 7),
    **dict.fromkeys(("aout", "august", "aug"), 8),
    **dict.fromkeys(("septembre", "sept", "september", "sep"), 9),
    **dict.fromkeys(("octobre", "october", "oct"), 10),
    **dict.fromkeys(("novembre", "november", "nov"), 11),
    **dict.fromkeys(("decembre", "december", "dec"), 12),
}
DATE_TOKEN = re.compile(
    r"\b(?:(?P<y1>\d{4})-(?P<m1>\d{1,2})-(?P<d1>\d{1,2})"
    r"|(?P<d2>\d{1,2})[/.](?P<m2>\d{1,2})[/.](?P<y2>\d{4})"
    r"|(?P<d3>\d{1,2})(?:er)?\s+(?P<mn3>[a-z]{3,9})\.?\s+(?P<y3>\d{4})"
    r"|(?P<mn4>[a-z]{3,9})\.?\s+(?P<d4>\d{1,2}),?\s+(?P<y4>\d{4}))\b"
)
DATE_LABEL = re.compile(r"\bdate[ds]?\b")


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


def _date_from_match(m: re.Match[str]) -> date | None:
    g = m.groupdict()
    try:
        if g["y1"]:
            return date(int(g["y1"]), int(g["m1"]), int(g["d1"]))
        if g["y2"]:
            return date(int(g["y2"]), int(g["m2"]), int(g["d2"]))  # day first (European documents)
        name, day, year = (g["mn3"], g["d3"], g["y3"]) if g["y3"] else (g["mn4"], g["d4"], g["y4"])
        month = MONTHS.get(name)
        return date(int(year), month, int(day)) if month else None
    except (TypeError, ValueError):  # impossible dates such as 31/02/2026
        return None


def find_dates(line: str) -> list[date]:
    """Valid dates in a line: ISO, dd/mm/yyyy, dd.mm.yyyy, 18 novembre 2026, 21 Nov 2026, Nov 21, 2026.

    Day-first is assumed for numeric dates (European documents).
    """
    folded = unicodedata.normalize("NFKD", line).encode("ascii", "ignore").decode().lower()  # keeps hyphens
    return [d for m in DATE_TOKEN.finditer(folded) if (d := _date_from_match(m)) is not None]


def parse_doc_date(raw: str) -> date | None:
    """Parse a single date string in any supported format."""
    dates = find_dates(raw)
    return dates[0] if dates else None


def find_total(text: str) -> _Field | None:
    """The estimate total: the most specific total label, the last amount on that line.

    Pre-tax and subtotal lines are ignored. Returns None when no labelled amount exists:
    the caller then records extraction_failed instead of guessing from unlabelled numbers.
    """
    best: tuple[int, _Field] | None = None
    for line in text.splitlines():
        norm = normalize_text(line)
        if EXCLUDED_TOTAL.search(norm):
            continue
        rank = next((i for i, label in enumerate(TOTAL_LABELS) if label.search(norm)), None)
        if rank is None:
            continue
        label_match = TOTAL_LABELS[rank].search(norm)
        assert label_match is not None
        tokens = AMOUNT_TOKEN.findall(line)
        if not tokens:
            continue
        # Keep the document's own spelling of the label when folding kept character positions.
        same_shape = len(norm) == len(line)
        label = line[label_match.start() : label_match.end()] if same_shape else label_match.group(0)
        field = _Field(label=label, value=tokens[-1])
        if best is None or rank <= best[0]:  # same rank: the later line wins (running totals)
            best = (rank, field)
    return best[1] if best else None


def find_estimate_date(text: str) -> _Field | None:
    """A date on a line labelled 'date', else the only date in the document; never a guess."""
    all_dates: list[date] = []
    for line in text.splitlines():
        dates = find_dates(line)
        if dates and DATE_LABEL.search(normalize_text(line)):
            return _Field(label="date", value=dates[0].isoformat())
        all_dates.extend(dates)
    distinct = sorted(set(all_dates))
    if len(distinct) == 1:
        return _Field(label="only date in document", value=distinct[0].isoformat())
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

        amount_field = find_total(text)
        amount = parse_amount(amount_field.value) if amount_field else None
        if amount_field and amount is not None:
            ttc = "ttc" in amount_field.label.lower().replace(".", "")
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
        date_field = find_estimate_date(text)
        doc_date = date.fromisoformat(date_field.value) if date_field else None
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
