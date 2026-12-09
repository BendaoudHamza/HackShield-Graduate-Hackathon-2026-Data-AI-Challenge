"""Document agent: repair estimates and invoices (PDF or plain text) -> pdf observations.

The field rules are deterministic. The document content is untrusted data: it is
only matched against fixed label patterns and never interpreted as instructions.

Scope of this version (see limitations in docs/EXTRACTION.md):
- PDF files with an embedded text layer (PyMuPDF), up to MAX_PDF_PAGES pages;
- plain-text documents such as data/sample-claim/repair-estimate.txt;
- "Label: value" lines in French or English;
- scanned PDFs without a text layer are transcribed by an optional PageReader
  (ocr.py) and parsed with the same rules; without a reader they return "low_quality".

Confidence values are fixed heuristics per extraction rule. They are not
calibrated probabilities.
"""

from __future__ import annotations

import re
import unicodedata

import pymupdf
from pydantic import ValidationError

from claimshield.agents import AgentRequest, AgentResult, Observation

from ._common import AssetLoader, Run, load, slug, to_iso_date
from ._llm import ModelOutputInvalid, ModelUnavailable
from .ocr import PageReader, render_pages

EXTRACTION_METHOD = "text_parser"
PDF_EXTRACTION_METHOD = "pymupdf"
MAX_PDF_PAGES = 50
LABELED_CONFIDENCE = 0.95
KEYWORD_CONFIDENCE = 0.9
# A transcription can misread characters, so OCR values get lower fixed confidences.
OCR_LABELED_CONFIDENCE = 0.8
OCR_KEYWORD_CONFIDENCE = 0.75
MAX_OCR_PAGES = 5  # each page is one billed model call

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
    """Pure extraction from decoded plain text (no asset access)."""
    return _extract_lines(request, [(None, text.splitlines())], EXTRACTION_METHOD, run)


def extract_from_pdf(request: AgentRequest, content: bytes, run: Run | None = None) -> AgentResult:
    """Extract from the embedded text layer of a PDF.

    A PDF without a text layer returns low_quality here; see extract_from_scanned_pdf.
    """
    run = run or Run("document")
    try:
        doc = pymupdf.open(stream=content, filetype="pdf")
    except Exception:  # PyMuPDF raises several unrelated types for corrupt files
        return run.fail("invalid_input")
    with doc:
        if doc.needs_pass:
            return run.fail("invalid_input")  # encrypted
        if doc.page_count > MAX_PDF_PAGES:
            return run.fail("invalid_input")
        try:
            pages = [(no, page.get_text("text").splitlines()) for no, page in enumerate(doc, start=1)]
        except Exception:
            return run.fail("extraction_failed")
    return _extract_lines(request, pages, PDF_EXTRACTION_METHOD, run)


def has_text_layer(content: bytes) -> bool:
    """False only for a readable, unencrypted PDF whose pages carry no text.

    Corrupt, encrypted or oversized files return True so that extract_from_pdf
    reports them with its usual error codes.
    """
    try:
        with pymupdf.open(stream=content, filetype="pdf") as doc:
            if doc.needs_pass or doc.page_count > MAX_PDF_PAGES:
                return True
            return any(page.get_text("text").strip() for page in doc)
    except Exception:
        return True


async def extract_from_scanned_pdf(request: AgentRequest, content: bytes, reader: PageReader,
                                   run: Run | None = None) -> AgentResult:
    """Transcribe a PDF without a text layer, then apply the same field rules."""
    run = run or Run("document")
    try:
        with pymupdf.open(stream=content, filetype="pdf") as doc:
            if doc.page_count == 0:
                return run.fail("low_quality")
            if doc.page_count > MAX_OCR_PAGES:
                return run.fail("invalid_input")
            images = render_pages(doc)
    except Exception:
        return run.fail("invalid_input")
    try:
        output = await reader.read(images)
    except ModelUnavailable:
        return run.fail("model_unavailable")
    except ModelOutputInvalid:
        return run.fail("schema_invalid")
    run.used_model(output.model)
    if len(output.pages) != len(images):
        return run.fail("schema_invalid")
    if output.truncated:
        run.error("extraction_failed")  # some text was cut: the result may be incomplete
    pages = [(no, page.lines if page.readable else []) for no, page in enumerate(output.pages, start=1)]
    return _extract_lines(request, pages, output.method, run,
                          confidences=(OCR_LABELED_CONFIDENCE, OCR_KEYWORD_CONFIDENCE))


def _extract_lines(request: AgentRequest, pages: list[tuple[int | None, list[str]]],
                   method: str, run: Run | None,
                   confidences: tuple[float, float] = (LABELED_CONFIDENCE, KEYWORD_CONFIDENCE)) -> AgentResult:
    """Shared rules. `pages` holds (page number or None for plain text, lines)."""
    run = run or Run("document")
    labeled_confidence, keyword_confidence = confidences
    lines = [(page, no, line) for page, page_lines in pages for no, line in enumerate(page_lines, start=1)]
    if not any(line.strip() for _, _, line in lines):
        return run.fail("low_quality")

    def emit(field: str, value, at: tuple[int | None, int], line: str, claim: str, confidence: float) -> None:
        page, line_no = at
        locator = f"page={page}" if page is not None else f"line={line_no}"
        attributes = {
            "field": field,
            "value": value,
            "extraction_method": method,
            "line": line_no,
            "source_text": line.strip(),
        }
        if page is not None:
            attributes["page"] = page
        try:
            run.evidences.append(Observation(
                evidence_id=evidence_id(request.asset_id, field),
                source_type="pdf",
                source_ref=f"{request.source_ref}#{locator}",
                claim=claim,
                confidence=confidence,
                attributes=attributes,
            ))
        except ValidationError:
            run.error("extraction_failed")

    doc_type = None
    for page, no, line in lines:
        norm = _normalize(line)
        for pattern, kind in DOC_TYPES:
            if pattern.search(norm):
                doc_type = kind
                label = "repair estimate" if kind == "repair_estimate" else "invoice"
                emit("document_type", kind, (page, no), line, f"The document is a {label}.", keyword_confidence)
                break
        if doc_type:
            break

    Where = tuple[int | None, int]  # (page, line number)
    totals: list[tuple[int, int | float, Where, str]] = []  # (priority, amount, where, line)
    dates: dict[str, tuple[str, Where, str]] = {}
    garage: tuple[str, Where, str] | None = None
    unreadable_dates = False

    for page, no, line in lines:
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
                    totals.append((priority, amount, (page, no), line))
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
                dates[date_field] = (iso, (page, no), line)
            continue

        if GARAGE_LABELS.match(label) and garage is None:
            garage = (value, (page, no), line)

    if totals:
        best = max(t[0] for t in totals)
        top = [t for t in totals if t[0] == best]
        if len({t[1] for t in top}) == 1:
            _, amount, at, line = top[0]
            emit("repair_amount_eur", amount, at, line,
                 f"The document states a total of {amount} EUR.", labeled_confidence)
        else:
            run.error("extraction_failed")  # conflicting totals: do not guess
    if unreadable_dates:
        run.error("extraction_failed")
    for field, (iso, at, line) in dates.items():
        label = "estimate date" if field == "estimate_date" else "invoice date"
        emit(field, iso, at, line, f"The document states the {label}: {iso}.", labeled_confidence)
    if garage:
        name, at, line = garage
        emit("garage_name", name, at, line, f"The document names the garage: {name}.", labeled_confidence)

    return run.finish()


class DocumentAgent:
    agent = "document"

    def __init__(self, loader: AssetLoader, reader: PageReader | None = None) -> None:
        self._loader = loader
        self._reader = reader  # None: scanned PDFs return low_quality

    async def extract(self, request: AgentRequest) -> AgentResult:
        run = Run("document")
        if request.source_type != "pdf":
            return run.fail("invalid_input")
        content = load(self._loader, request, run)
        if content is None:
            return run.finish()
        if content.lstrip()[:5] == b"%PDF-":
            if self._reader is not None and not has_text_layer(content):
                return await extract_from_scanned_pdf(request, content, self._reader, run)
            return extract_from_pdf(request, content, run)
        text = _decode(content)
        if text is None:
            return run.fail("invalid_input")
        return extract_from_text(request, text, run)
