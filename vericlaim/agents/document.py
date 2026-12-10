"""Document agent: extract repair-estimate facts from the claim's usable .txt/.pdf attachments.

Text is extracted deterministically (UTF-8/CP1252 for .txt, PyMuPDF for .pdf),
then labelled fields are parsed with regexes (``vericlaim.agents.estimate``).
A PDF page with less digital text than ``ocr_min_chars`` is treated as scanned:
it is rendered with PyMuPDF and read with Tesseract OCR (``vericlaim.agents.ocr``).
OCR never runs when digital text is available. Facts read through OCR carry the
OCR confidence (capped at the regex confidence) and ``status: low_quality`` when
that confidence is below ``OCR_LOW_CONFIDENCE``. No LLM. One failing document
never stops the others: each failure becomes an evidence with
``attributes.status = "extraction_failed"`` and confidence 0.

Evidence ids, for the n-th usable document (n > 1 adds ``-d<n>``) and the
k-th distinct value of a field (k > 1 adds ``-v<k>``):

* ``ev-pdf-document[-d<n>]``: what the document is, or why it could not be read;
* ``ev-pdf-estimate-<field>[-d<n>][-v<k>]``: one labelled field
  (amount, date, zones, reference, vehicle).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pymupdf

from vericlaim.agents.common import CONFIDENCE_FAILED, CONFIDENCE_REGEX, require_processable
from vericlaim.agents.estimate import LABEL_TEXT, REQUIRED_FIELDS, FieldValue, parse_estimate
from vericlaim.agents.ocr import OcrError, OcrResult, OcrUnavailableError, ocr_image
from vericlaim.config import Settings, get_settings
from vericlaim.models.evidence import Evidence, EvidenceStatus, SourceType
from vericlaim.models.intake import AttachmentCheck, AttachmentKind, IntakeResult

TEXT_ENCODINGS = ("utf-8-sig", "cp1252")  # UTF-8 first; CP1252 for French documents saved on Windows
OCR_DPI = 300  # rendering resolution for scanned pages; Tesseract works best around 300 dpi
OCR_LOW_CONFIDENCE = 0.6  # below this mean OCR confidence, OCR-derived facts are marked low_quality
METHOD_PDF = "pymupdf"
METHOD_OCR = "ocr:tesseract"

pymupdf.TOOLS.mupdf_display_errors(False)  # report failures as evidence, not as console noise


class TextExtractionError(Exception):
    """A document's text could not be obtained."""


@dataclass
class ExtractedText:
    text: str
    method: str  # "text:utf-8-sig", "text:cp1252", "pymupdf", "ocr:tesseract", "pymupdf+ocr:tesseract"
    page: int | None = None  # page holding the fields (single-page estimates); None for .txt
    ocr_pages: tuple[int, ...] = ()  # 1-based pages whose text comes from OCR
    ocr_confidence: float | None = None  # lowest mean OCR confidence over ocr_pages; None without OCR
    ocr_warning: str | None = None  # OCR failed on some scanned page, but other pages had text
    page_texts: tuple[tuple[int, str], ...] = ()  # 1-based PDF page numbers and their text


def extract_text(path: Path, settings: Settings | None = None) -> ExtractedText:
    """Return the document's text or raise ``TextExtractionError`` with a readable reason."""
    suffix = path.suffix.lower()
    if suffix == ".txt":
        return _extract_txt(path)
    if suffix == ".pdf":
        return _extract_pdf(path, settings or get_settings())
    raise TextExtractionError(f"unsupported document type '{suffix}'")


def _extract_txt(path: Path) -> ExtractedText:
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise TextExtractionError(f"cannot read file: {exc.strerror or exc}") from exc
    if b"\x00" in data:
        raise TextExtractionError("file contains binary data (NUL bytes); not a text document")
    for encoding in TEXT_ENCODINGS:
        try:
            text = data.decode(encoding)
        except UnicodeDecodeError:
            continue
        if not text.strip():
            raise TextExtractionError("document contains no text")
        return ExtractedText(text=text, method=f"text:{encoding}")
    raise TextExtractionError(f"text is not valid {' or '.join(TEXT_ENCODINGS)}")


def _ocr_page(page: Any, settings: Settings) -> OcrResult:
    """Render one PDF page and read it with Tesseract."""
    try:
        from PIL import Image
    except ImportError as exc:
        raise OcrUnavailableError("Pillow is not installed") from exc
    pix = page.get_pixmap(dpi=OCR_DPI, alpha=False)
    image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    return ocr_image(image, lang=settings.ocr_lang, tesseract_cmd=settings.tesseract_cmd)


def _extract_pdf(path: Path, settings: Settings) -> ExtractedText:
    ocr_results: dict[int, OcrResult] = {}  # 0-based page index -> OCR result
    ocr_errors: dict[int, OcrError] = {}
    try:
        with pymupdf.open(path, filetype="pdf") as doc:
            if doc.needs_pass:
                raise TextExtractionError("PDF is password-protected")
            if doc.page_count == 0:
                raise TextExtractionError("PDF has no pages (corrupted or empty)")
            pages = [page.get_text() for page in doc]
            # A page with (almost) no digital text is treated as scanned. ocr_min_chars = 0 disables OCR.
            scanned = [i for i, p in enumerate(pages) if len(p.strip()) < settings.ocr_min_chars]
            for i in scanned:
                try:
                    ocr_results[i] = _ocr_page(doc[i], settings)
                except OcrUnavailableError as exc:  # same cause for every page: stop trying
                    ocr_errors.update({j: exc for j in scanned if j not in ocr_results})
                    break
                except OcrError as exc:
                    ocr_errors[i] = exc
    except TextExtractionError:
        raise
    except Exception as exc:  # PyMuPDF raises several error types for damaged files
        raise TextExtractionError(f"PDF cannot be opened: {exc}") from exc

    ocr_pages = []
    for i, result in sorted(ocr_results.items()):
        if len(result.text.strip()) > len(pages[i].strip()):  # OCR also reads the page's digital text
            pages[i] = result.text
            ocr_pages.append(i)

    if not any(p.strip() for p in pages):
        if ocr_errors:
            reason = f"OCR failed: {next(iter(ocr_errors.values()))}"
        elif ocr_results:
            reason = "OCR found no text either"
        else:
            reason = "OCR is disabled"
        raise TextExtractionError(f"PDF has no extractable text (scanned image?); {reason}")

    page_texts = tuple(enumerate(pages, start=1))
    text_pages = [i for i, p in page_texts if p.strip()]
    ocr_page_numbers = tuple(i + 1 for i in ocr_pages)
    if not ocr_page_numbers:
        method = METHOD_PDF
    elif set(text_pages) <= set(ocr_page_numbers):
        method = METHOD_OCR
    else:
        method = f"{METHOD_PDF}+{METHOD_OCR}"
    warning = None
    if ocr_errors:
        failed = ", ".join(str(i + 1) for i in sorted(ocr_errors))
        warning = f"OCR failed on page(s) {failed}: {next(iter(ocr_errors.values()))}"
    return ExtractedText(
        text="\n".join(pages),
        method=method,
        page=text_pages[0] if len(text_pages) == 1 else None,
        ocr_pages=ocr_page_numbers,
        ocr_confidence=min(ocr_results[i].confidence for i in ocr_pages) if ocr_pages else None,
        ocr_warning=warning,
        page_texts=page_texts,
    )


def _ref(attachment: AttachmentCheck, page: int | None, label: str | None = None) -> str:
    ref = attachment.path
    if page is not None:
        ref += f"#page={page}"
        return f"{ref}&field={label}" if label else ref
    return f"{ref}#{label}" if label else ref


def _evidence(evidence_id: str, text: str, ref: str, confidence: float, **attributes: Any) -> Evidence:
    return Evidence(evidence_id=evidence_id, source_type=SourceType.PDF, source_ref=ref, claim=text,
                    confidence=confidence, attributes=attributes)


def _failed(evidence_id: str, text: str, ref: str, reason: str, **attributes: Any) -> Evidence:
    return _evidence(evidence_id, text, ref, CONFIDENCE_FAILED,
                     status=EvidenceStatus.EXTRACTION_FAILED.value, reason=reason, **attributes)


def _field_fact(name: str, fv: FieldValue) -> tuple[str, dict[str, Any]]:
    if name == "amount":
        return f"The repair estimate states a total of {fv.value:g} EUR TTC.", {"amount_eur": fv.value}
    if name == "date":
        return f"The repair estimate is dated {fv.value.isoformat()}.", {"estimate_date": fv.value.isoformat()}
    if name == "zones":
        return (f"The repair estimate covers the zone(s): {', '.join(fv.value)}.",
                {"zones": fv.value, "zones_text": fv.raw})
    label = {"reference": "reference", "vehicle": "vehicle"}[name]
    return f"The repair estimate {label} is '{fv.value}'.", {name: fv.value}


def _document_evidences(attachment: AttachmentCheck, suffix: str, settings: Settings) -> list[Evidence]:
    doc_id = f"ev-pdf-document{suffix}"
    common: dict[str, Any] = {"document": attachment.path}
    try:
        extracted = extract_text(attachment.resolved_path, settings)
    except TextExtractionError as exc:
        return [_failed(doc_id, f"The text of document '{attachment.path}' could not be extracted.",
                        _ref(attachment, None), str(exc), **common)]

    parsed = parse_estimate(extracted.text, page_texts=extracted.page_texts)
    common["extraction_method"] = extracted.method
    confidence = CONFIDENCE_REGEX
    quality: dict[str, Any] = {}  # status of the facts that were read; failures keep extraction_failed
    if extracted.ocr_pages:
        common["ocr_pages"] = list(extracted.ocr_pages)
        common["ocr_confidence"] = extracted.ocr_confidence
        confidence = min(CONFIDENCE_REGEX, extracted.ocr_confidence or 0.0)
        if confidence < OCR_LOW_CONFIDENCE:
            quality = {"status": EvidenceStatus.LOW_QUALITY.value}
    if extracted.ocr_warning:
        common["ocr_warning"] = extracted.ocr_warning
    if not parsed.is_estimate:
        return [_failed(doc_id, f"Document '{attachment.path}' was not recognised as a repair estimate.",
                        _ref(attachment, extracted.page), "no repair-estimate title or labelled estimate field found",
                        document_type="unknown", **common)]

    evidences = [_evidence(doc_id, f"Document '{attachment.path}' is a repair estimate.", _ref(attachment, extracted.page),
                           confidence, document_type="repair_estimate", title_found=parsed.title_found,
                           **quality, **common)]
    for name in (*REQUIRED_FIELDS, "reference", "vehicle"):
        base_id = f"ev-pdf-estimate-{name}{suffix}"
        label = LABEL_TEXT[name]
        values = parsed.fields.get(name, [])
        if not values:
            if name in REQUIRED_FIELDS:
                evidences.append(_failed(base_id, f"The repair estimate field '{label}' was not found.",
                                         _ref(attachment, extracted.page, label), "label not found", field=name, **common))
            continue
        for k, fv in enumerate(values, start=1):
            evidence_id = base_id if k == 1 else f"{base_id}-v{k}"
            ref = _ref(attachment, fv.page or extracted.page, label)
            if fv.error:
                evidences.append(_failed(evidence_id, f"The repair estimate field '{label}' "
                                         f"could not be parsed ('{fv.raw}').", ref, fv.error,
                                         field=name, raw_value=fv.raw, **common))
                continue
            text, attributes = _field_fact(name, fv)
            evidences.append(_evidence(evidence_id, text, ref, confidence,
                                       raw_value=fv.raw, **attributes, **quality, **common))
    return evidences


def run(intake: IntakeResult, *, settings: Settings | None = None) -> list[Evidence]:
    """Extract evidences from every usable document attachment, in claim order.

    Raises ``IntakeNotProcessableError`` if ``intake.can_proceed`` is false.
    Returns an empty list when the claim has no usable document (the missing
    repair estimate is reported by the form/policy agent). ``settings`` defaults
    to ``get_settings()`` (OCR language, Tesseract path, scanned-page threshold).
    """
    require_processable(intake)
    settings = settings or get_settings()
    evidences: list[Evidence] = []
    for n, attachment in enumerate(intake.usable_attachments(AttachmentKind.DOCUMENT), start=1):
        evidences += _document_evidences(attachment, "" if n == 1 else f"-d{n}", settings)
    return evidences
