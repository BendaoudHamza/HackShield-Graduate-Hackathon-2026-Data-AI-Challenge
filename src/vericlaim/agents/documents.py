"""Repair-estimate parsing and evidence emission.

Estimates are reduced to the same :class:`EstimateFields` structure whatever their
container: the parser is label-driven and works on the extracted text. Values are parsed
defensively — French and English number formats, ISO and day-first dates — and every
parsed field carries the confidence that downstream stages use.

Text values (reference, vehicle, zone) are canonicalised to ASCII lowercase so that
comparisons against image zones and other documents are stable.
"""

from __future__ import annotations

import datetime as dt
import re
import unicodedata
from decimal import Decimal, InvalidOperation
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from vericlaim.agents.common import (
    fold_text,
    format_amount,
    json_number,
    unique_evidence_id,
)
from vericlaim.agents.ocr import extract_pdf_text as ocr_extract_pdf_text
from vericlaim.agents.ocr import extract_text as ocr_extract_text
from vericlaim.agents.ocr import looks_like_estimate
from vericlaim.contracts.claim import Attachment, AttachmentKind
from vericlaim.contracts.evidence import Evidence, SourceType
from vericlaim.contracts.errors import ErrorState, ValidationIssue

_NUMBER_RE = re.compile(r"(?P<num>\d[\d\s.,]*\d|\d)")

_DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d.%m.%Y", "%d-%m-%Y")

_FIELD_LABELS: dict[str, tuple[str, ...]] = {
    "reference": ("reference", "ref"),
    "vehicle": ("vehicule", "vehicle"),
    "zone": ("zone", "localisation", "location"),
    "amount": ("montant total ttc", "montant ttc", "montant", "amount", "total ttc"),
    "date": ("date du devis", "date", "estimate date"),
}

# Longest labels first so "montant total ttc" wins over "montant".
_LABELS = sorted(
    (
        (label, field)
        for field, labels in _FIELD_LABELS.items()
        for label in labels
    ),
    key=lambda item: len(item[0]),
    reverse=True,
)

# OCR strips inter-word spaces; compact labels keep those lines parseable.
_COMPACT_LABELS = [(label.replace(" ", ""), field) for label, field in _LABELS]

_CONF_TEXT = 0.95
_CONF_TYPED = 0.92


class EstimateFields(BaseModel):
    """The fields extracted from a repair estimate."""

    model_config = ConfigDict(extra="forbid")

    reference: str | None = None
    vehicle: str | None = None
    zone: str | None = None
    amount_eur: Decimal | None = Field(default=None, ge=0)
    date: dt.date | None = None
    field_confidence: dict[str, float] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)

    @property
    def is_empty(self) -> bool:
        return not any(
            (self.reference, self.vehicle, self.zone, self.amount_eur, self.date)
        )


def normalize_line(line: str) -> str:
    """Fold a line to ASCII lowercase with collapsed whitespace."""
    return fold_text(line)


def match_label(normalized_line: str) -> tuple[str, str] | None:
    """Return ``(field, value)`` when a normalised line opens with a known label.

    A label must end at a non-word character; the optional separator (``:``, ``=``,
    ``-``) and surrounding spaces are ignored so both ``Montant total TTC: 1850 EUR``
    and ``montant 1850`` are understood.
    """
    for label, field in _LABELS:
        if not normalized_line.startswith(label):
            continue
        remainder = normalized_line[len(label):]
        if remainder and (remainder[0].isalnum() or remainder[0] == "_"):
            continue
        remainder = remainder.strip()
        if remainder.startswith((":", "=", "-")):
            remainder = remainder[1:].strip()
        if remainder:
            return field, remainder
    return None


def match_compact_label(compact_line: str) -> tuple[str, str] | None:
    """Label matching without inter-word spaces, for OCR output."""
    for label, field in _COMPACT_LABELS:
        if not compact_line.startswith(label):
            continue
        remainder = compact_line[len(label):]
        if remainder and (remainder[0].isalnum() or remainder[0] == "_"):
            continue
        remainder = remainder.strip()
        if remainder.startswith((":", "=", "-")):
            remainder = remainder[1:].strip()
        if remainder:
            return field, remainder
    return None


def _decimal_from_token(token: str) -> Decimal | None:
    """Interpret a numeric token written in French or English conventions."""
    compact = token.replace(" ", "")
    if not compact:
        return None
    if "." in compact and "," in compact:
        decimal_sep = "." if compact.rfind(".") > compact.rfind(",") else ","
        thousands_sep = "," if decimal_sep == "." else "."
        compact = compact.replace(thousands_sep, "").replace(decimal_sep, ".")
    elif compact.count(",") == 1:
        head, tail = compact.split(",")
        compact = f"{head}.{tail}" if len(tail) <= 2 else f"{head}{tail}"
    elif compact.count(",") > 1:
        compact = compact.replace(",", "")
    elif compact.count(".") == 1:
        head, tail = compact.split(".")
        compact = compact if len(tail) <= 2 else f"{head}{tail}"
    elif compact.count(".") > 1:
        compact = compact.replace(".", "")
    try:
        value = Decimal(compact)
    except InvalidOperation:
        return None
    if value < 0:
        return None
    return value.quantize(Decimal("0.01"))


def parse_amount(raw: str) -> Decimal | None:
    """Extract a monetary amount from a free-form value."""
    text = raw.replace("\u00a0", " ").replace("\u202f", " ").lower()
    match = _NUMBER_RE.search(text)
    if match is None:
        return None
    return _decimal_from_token(match.group("num"))


def parse_date(raw: str) -> dt.date | None:
    """Parse an ISO or day-first date."""
    text = raw.strip()
    for fmt in _DATE_FORMATS:
        try:
            return dt.datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def parse_estimate_text(text: str) -> EstimateFields:
    """Parse labelled estimate fields from plain text."""
    fields = EstimateFields()
    for line in text.splitlines():
        normalized = normalize_line(line)
        if not normalized:
            continue
        matched = match_label(normalized)
        if matched is None:
            matched = match_compact_label(normalized.replace(" ", ""))
        if matched is None:
            continue
        field, value = matched
        if field in ("reference", "vehicle", "zone"):
            attribute = field
            previous = getattr(fields, attribute)
            if previous is not None and previous != value:
                fields.notes.append(
                    f"duplicate label {attribute!r}: keeping the last value"
                )
            setattr(fields, attribute, value)
            fields.field_confidence[attribute] = _CONF_TEXT
        elif field == "amount":
            amount = parse_amount(value)
            if amount is None:
                fields.notes.append(f"unreadable amount value: {value!r}")
                continue
            if fields.amount_eur is not None and fields.amount_eur != amount:
                fields.notes.append("duplicate amount label: keeping the last value")
            fields.amount_eur = amount
            fields.field_confidence["amount_eur"] = _CONF_TYPED
        elif field == "date":
            date = parse_date(value)
            if date is None:
                fields.notes.append(f"unreadable date value: {value!r}")
                continue
            if fields.date is not None and fields.date != date:
                fields.notes.append("duplicate date label: keeping the last value")
            fields.date = date
            fields.field_confidence["date"] = _CONF_TYPED
    return fields


def estimate_evidence(
    fields: EstimateFields,
    source_ref: str,
    taken: set[str],
) -> list[Evidence]:
    """Turn parsed estimate fields into evidence entries."""
    items: list[Evidence] = []

    def add(
        base: str,
        claim: str,
        attributes: dict[str, object],
        confidence: float,
    ) -> None:
        evidence_id = unique_evidence_id(base, taken)
        taken.add(evidence_id)
        items.append(
            Evidence(
                evidence_id=evidence_id,
                source_type=SourceType.PDF,
                source_ref=source_ref,
                claim=claim,
                confidence=confidence,
                attributes=attributes,
            )
        )

    if fields.amount_eur is not None:
        add(
            "ev-pdf-estimate-amount",
            (
                "Le devis de reparation indique un montant de "
                f"{format_amount(fields.amount_eur)} EUR TTC."
            ),
            {"amount_eur": json_number(fields.amount_eur)},
            fields.field_confidence.get("amount_eur", 0.9),
        )
    if fields.date is not None:
        add(
            "ev-pdf-estimate-date",
            f"Le devis est date du {fields.date.isoformat()}.",
            {"date": fields.date.isoformat()},
            fields.field_confidence.get("date", 0.9),
        )
    if fields.zone:
        add(
            "ev-pdf-estimate-zone",
            f"La zone de reparation declaree est : {fields.zone}.",
            {"zone": fields.zone},
            fields.field_confidence.get("zone", 0.9),
        )
    if fields.reference:
        add(
            "ev-pdf-estimate-reference",
            f"Le devis porte la reference {fields.reference}.",
            {"reference": fields.reference},
            fields.field_confidence.get("reference", 0.9),
        )
    if fields.vehicle:
        add(
            "ev-pdf-estimate-vehicle",
            f"Le devis concerne le vehicule {fields.vehicle}.",
            {"vehicle": fields.vehicle},
            fields.field_confidence.get("vehicle", 0.9),
        )
    return items


def extract_pdf_text(path: Path) -> tuple[str, list[str]]:
    """Extract the text layer of a PDF.

    Returns the text and notes. A PDF without a text layer (typically a scan) yields
    empty text and a ``no_text_layer`` note; the caller turns that into an
    ``extraction_failed`` issue. Reading failures of any origin are reported the same
    way instead of aborting the pipeline.
    """
    from pypdf import PdfReader

    try:
        reader = PdfReader(str(path))
        pages = [page.extract_text() or "" for page in reader.pages]
    except Exception as exc:  # pypdf raises several unrelated error types
        return "", [f"unreadable_pdf: {exc}"]
    text = "\n".join(pages).strip()
    notes: list[str] = []
    if not text:
        notes.append("no_text_layer")
    return text, notes


class DocumentResult(BaseModel):
    """The outcome of processing one document attachment."""

    model_config = ConfigDict(extra="forbid")

    attachment: str
    fields: EstimateFields = Field(default_factory=EstimateFields)
    evidence: list[Evidence] = Field(default_factory=list)
    issues: list[ValidationIssue] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


def _issue(
    state: ErrorState,
    code: str,
    message: str,
    attachment: str,
) -> ValidationIssue:
    return ValidationIssue(state=state, code=code, message=message, attachment=attachment)


def process_estimate(attachment: Attachment, taken: set[str]) -> DocumentResult:
    """Extract a repair estimate from a text document or a PDF.

    Unreadable files and PDFs without a text layer produce ``extraction_failed``
    issues; the rest of the claim is unaffected.
    """
    reference = attachment.relative_path

    if attachment.kind is AttachmentKind.DOCUMENT:
        try:
            text = attachment.path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            return DocumentResult(
                attachment=reference,
                issues=[
                    _issue(
                        ErrorState.EXTRACTION_FAILED,
                        "estimate_unreadable",
                        f"{reference} cannot be read: {exc}",
                        reference,
                    )
                ],
            )
        notes: list[str] = []
    elif attachment.kind is AttachmentKind.PDF:
        text, notes = extract_pdf_text(attachment.path)
        if not text:
            ocr_text, ocr_notes = ocr_extract_pdf_text(attachment.path)
            notes = notes + ocr_notes
            text = ocr_text
        if not text:
            detail = "; ".join(notes) or "empty document"
            return DocumentResult(
                attachment=reference,
                notes=notes,
                issues=[
                    _issue(
                        ErrorState.EXTRACTION_FAILED,
                        "pdf_without_text_layer",
                        f"{reference} has no extractable text layer ({detail})",
                        reference,
                    )
                ],
            )
    else:
        return DocumentResult(
            attachment=reference,
            issues=[
                _issue(
                    ErrorState.EXTRACTION_FAILED,
                    "document_type_unsupported",
                    f"{reference} is not a supported estimate document",
                    reference,
                )
            ],
        )

    fields = parse_estimate_text(text)
    issues: list[ValidationIssue] = []
    if fields.is_empty:
        issues.append(
            _issue(
                ErrorState.EXTRACTION_FAILED,
                "estimate_fields_missing",
                f"{reference}: no estimate field could be extracted",
                reference,
            )
        )
        return DocumentResult(
            attachment=reference,
            fields=fields,
            notes=notes,
            issues=issues,
        )

    evidence = estimate_evidence(fields, reference, taken)
    return DocumentResult(
        attachment=reference,
        fields=fields,
        evidence=evidence,
        notes=notes,
        issues=issues,
    )


def process_scanned_estimate(
    attachment: Attachment,
    taken: set[str],
) -> DocumentResult:
    """OCR a scanned estimate image and parse its fields.

    An image that does not look like a document returns an empty result without
    issues, so the caller can fall back to damage-photo assessment. A document-like
    scan with unusable text or no extractable field yields an ``extraction_failed``
    issue and routes the claim to review.
    """
    reference = attachment.relative_path
    text, notes = ocr_extract_text(attachment.path)
    if not text or not looks_like_estimate(text):
        return DocumentResult(attachment=reference, notes=notes)

    fields = parse_estimate_text(text)
    if fields.is_empty:
        return DocumentResult(
            attachment=reference,
            fields=fields,
            notes=notes,
            issues=[
                _issue(
                    ErrorState.EXTRACTION_FAILED,
                    "estimate_fields_missing",
                    f"{reference}: scanned estimate produced no extractable field",
                    reference,
                )
            ],
        )
    evidence = estimate_evidence(fields, reference, taken)
    return DocumentResult(
        attachment=reference,
        fields=fields,
        evidence=evidence,
        notes=notes,
    )
