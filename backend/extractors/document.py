"""Document agent: plain-text repair estimates and invoices -> pdf observations.

Deterministic, no AI model. The document content is untrusted data: it is only
matched against fixed label patterns and never interpreted as instructions.

Scope of this version (see limitations in docs/EXTRACTION.md):
- plain-text documents such as data/sample-claim/repair-estimate.txt;
- "Label: value" lines in French or English;
- real PDF files are refused with "extraction_failed" until PDF parsing lands.

Confidence values are fixed heuristics per extraction rule. They are not
calibrated probabilities.
"""

from __future__ import annotations

import re
import unicodedata

from pydantic import ValidationError

from claimshield.agents import AgentRequest, AgentResult, Observation

from ._common import AssetLoader, Run, load, slug, to_iso_date

EXTRACTION_METHOD = "text_parser"
LABELED_CONFIDENCE = 0.95
KEYWORD_CONFIDENCE = 0.9

# (pattern on the normalized label, priority). Higher priority wins. Amounts
# including VAT beat generic totals; pre-tax totals are never the repair amount.
TOTAL_LABELS = [
    (re.compile(r"\b(total|montant)\b.*\b(ttc|toutes taxes|incl\.? vat|including vat)\b"), 2),
    (re.compile(r"^(montant total|total a payer|total amount|amount due|grand total)$"), 1),
    (re.compile(r"^total$"), 1),
]
PRE_TAX = re.compile(r"\b(ht|hors taxes?|excl\.? vat|net|subtotal|sous[- ]total)\b")
ESTIMATE_DATE_LABELS = re.compile(r"^(date du devis|date devis|estimate date|quote date)$")
INVOICE_DATE_LABELS = re.compile(r"^(date de (la )?facture|date facture|invoice date)$")
GENERIC_DATE_LABEL = re.compile(r"^(date|date d'emission|issue date)$")
GARAGE_LABELS = re.compile(r"^(garage|garage name|carrosserie|reparateur|repairer|repair shop)$")
DOC_TYPES = [
    (re.compile(r"\b(devis|estimate|quote|quotation)\b"), "repair_estimate"),
    (re.compile(r"\b(facture|invoice)\b"), "invoice"),
]

_NUMBER = re.compile(r"\d[\d\s  .,']*")
_CURRENCY = re.compile(r"(€|\beur\b|\beuros?\b)", re.IGNORECASE)


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", text).strip().lower()


def parse_eur(text: str) -> int | float | None:
    """Parse one EUR amount such as '1850 EUR', '1 850,00 €' or '€1,850.00'.

    Returns None when there is no currency marker or not exactly one number.
    """
    if not _CURRENCY.search(text):
        return None
    numbers = [n.strip(" .,'  ") for n in _NUMBER.findall(text)]
    numbers = [n for n in numbers if n]
    if len(numbers) != 1:
        return None
    token = re.sub(r"[\s  ']", "", numbers[0])
    if "." in token and "," in token:
        decimal = "." if token.rfind(".") > token.rfind(",") else ","
        thousands = "," if decimal == "." else "."
        token = token.replace(thousands, "").replace(decimal, ".")
    elif "," in token or "." in token:
        sep = "," if "," in token else "."
        parts = token.split(sep)
        if len(parts) > 2 or len(parts[-1]) == 3:
            token = token.replace(sep, "")  # thousands separators
        else:
            token = token.replace(sep, ".")
    try:
        value = float(token)
    except ValueError:
        return None
    return int(value) if value.is_integer() else round(value, 2)


def _decode(content: bytes) -> str | None:
    if b"\x00" in content:
        return None
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    return None


def evidence_id(asset_id: str, field: str) -> str:
    return f"ev-pdf-{slug(asset_id)}-{slug(field)}"


def extract_from_text(request: AgentRequest, text: str, run: Run | None = None) -> AgentResult:
    """Pure extraction from decoded document text (no asset access)."""
    run = run or Run("document")
    lines = text.splitlines()
    if not any(line.strip() for line in lines):
        return run.fail("low_quality")

    def emit(field: str, value, line_no: int, line: str, claim: str, confidence: float) -> None:
        try:
            run.evidences.append(Observation(
                evidence_id=evidence_id(request.asset_id, field),
                source_type="pdf",
                source_ref=f"{request.source_ref}#line={line_no}",
                claim=claim,
                confidence=confidence,
                attributes={
                    "field": field,
                    "value": value,
                    "extraction_method": EXTRACTION_METHOD,
                    "line": line_no,
                    "source_text": line.strip(),
                },
            ))
        except ValidationError:
            run.error("extraction_failed")

    doc_type = None
    for no, line in enumerate(lines, start=1):
        norm = _normalize(line)
        for pattern, kind in DOC_TYPES:
            if pattern.search(norm):
                doc_type = kind
                label = "repair estimate" if kind == "repair_estimate" else "invoice"
                emit("document_type", kind, no, line, f"The document is a {label}.", KEYWORD_CONFIDENCE)
                break
        if doc_type:
            break

    totals: list[tuple[int, int | float, int, str]] = []  # (priority, amount, line_no, line)
    dates: dict[str, tuple[str, int, str]] = {}
    garage: tuple[str, int, str] | None = None
    unreadable_dates = False

    for no, line in enumerate(lines, start=1):
        if ":" not in line:
            continue
        raw_label, raw_value = line.split(":", 1)
        label, value = _normalize(raw_label), raw_value.strip()
        if not value:
            continue

        if not PRE_TAX.search(label):
            priority = max((p for pattern, p in TOTAL_LABELS if pattern.search(label)), default=0)
            if priority:
                amount = parse_eur(value)
                if amount is None:
                    run.error("extraction_failed")
                else:
                    totals.append((priority, amount, no, line))
                continue

        date_field = None
        if ESTIMATE_DATE_LABELS.match(label):
            date_field = "estimate_date"
        elif INVOICE_DATE_LABELS.match(label):
            date_field = "invoice_date"
        elif GENERIC_DATE_LABEL.match(label) and doc_type:
            date_field = "estimate_date" if doc_type == "repair_estimate" else "invoice_date"
        if date_field:
            iso = to_iso_date(value)
            if iso is None:
                unreadable_dates = True
            elif date_field not in dates:
                dates[date_field] = (iso, no, line)
            continue

        if GARAGE_LABELS.match(label) and garage is None:
            garage = (value, no, line)

    if totals:
        best = max(t[0] for t in totals)
        top = [t for t in totals if t[0] == best]
        if len({t[1] for t in top}) == 1:
            _, amount, no, line = top[0]
            emit("repair_amount_eur", amount, no, line,
                 f"The document states a total of {amount} EUR.", LABELED_CONFIDENCE)
        else:
            run.error("extraction_failed")  # conflicting totals: do not guess
    if unreadable_dates:
        run.error("extraction_failed")
    for field, (iso, no, line) in dates.items():
        label = "estimate date" if field == "estimate_date" else "invoice date"
        emit(field, iso, no, line, f"The document states the {label}: {iso}.", LABELED_CONFIDENCE)
    if garage:
        name, no, line = garage
        emit("garage_name", name, no, line, f"The document names the garage: {name}.", LABELED_CONFIDENCE)

    return run.finish()


class DocumentAgent:
    agent = "document"

    def __init__(self, loader: AssetLoader) -> None:
        self._loader = loader

    async def extract(self, request: AgentRequest) -> AgentResult:
        run = Run("document")
        if request.source_type != "pdf":
            return run.fail("invalid_input")
        content = load(self._loader, request, run)
        if content is None:
            return run.finish()
        if content.lstrip().startswith(b"%PDF"):
            return run.fail("extraction_failed")  # PDF parsing not implemented yet
        text = _decode(content)
        if text is None:
            return run.fail("invalid_input")
        return extract_from_text(request, text, run)
