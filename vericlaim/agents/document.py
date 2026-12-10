"""Document agent: extract repair-estimate facts from the claim's usable .txt/.pdf attachments.

Text is extracted deterministically (UTF-8/CP1252 for .txt, PyMuPDF for .pdf),
then labelled fields are parsed with regexes (``vericlaim.agents.estimate``).
No OCR, no LLM. One failing document never stops the others: each failure
becomes an evidence with ``attributes.status = "extraction_failed"`` and
confidence 0.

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
from vericlaim.models.evidence import Evidence, EvidenceStatus, SourceType
from vericlaim.models.intake import AttachmentCheck, AttachmentKind, IntakeResult

TEXT_ENCODINGS = ("utf-8-sig", "cp1252")  # UTF-8 first; CP1252 for French documents saved on Windows

pymupdf.TOOLS.mupdf_display_errors(False)  # report failures as evidence, not as console noise


class TextExtractionError(Exception):
    """A document's text could not be obtained."""


@dataclass
class ExtractedText:
    text: str
    method: str  # "text:utf-8-sig", "text:cp1252", "pymupdf"
    page: int | None = None  # page holding the fields (single-page estimates); None for .txt


def extract_text(path: Path) -> ExtractedText:
    """Return the document's text or raise ``TextExtractionError`` with a readable reason."""
    suffix = path.suffix.lower()
    if suffix == ".txt":
        return _extract_txt(path)
    if suffix == ".pdf":
        return _extract_pdf(path)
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


def _extract_pdf(path: Path) -> ExtractedText:
    try:
        with pymupdf.open(path, filetype="pdf") as doc:
            if doc.needs_pass:
                raise TextExtractionError("PDF is password-protected")
            if doc.page_count == 0:
                raise TextExtractionError("PDF has no pages (corrupted or empty)")
            pages = [page.get_text() for page in doc]
    except TextExtractionError:
        raise
    except Exception as exc:  # PyMuPDF raises several error types for damaged files
        raise TextExtractionError(f"PDF cannot be opened: {exc}") from exc
    if not any(p.strip() for p in pages):
        raise TextExtractionError("PDF has no extractable text (scanned image? OCR is not supported)")
    text_pages = [i for i, p in enumerate(pages, start=1) if p.strip()]
    return ExtractedText(text="\n".join(pages), method="pymupdf", page=text_pages[0] if len(text_pages) == 1 else None)


def _ref(attachment: AttachmentCheck, extracted: ExtractedText | None, label: str | None = None) -> str:
    ref = attachment.path
    if extracted is not None and extracted.page is not None:
        ref += f"#page={extracted.page}"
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


def _document_evidences(attachment: AttachmentCheck, suffix: str) -> list[Evidence]:
    doc_id = f"ev-pdf-document{suffix}"
    common = {"document": attachment.path}
    try:
        extracted = extract_text(attachment.resolved_path)
    except TextExtractionError as exc:
        return [_failed(doc_id, f"The text of document '{attachment.path}' could not be extracted.",
                        _ref(attachment, None), str(exc), **common)]

    parsed = parse_estimate(extracted.text)
    common["extraction_method"] = extracted.method
    if not parsed.is_estimate:
        return [_failed(doc_id, f"Document '{attachment.path}' was not recognised as a repair estimate.",
                        _ref(attachment, extracted), "no repair-estimate title or labelled estimate field found",
                        document_type="unknown", **common)]

    evidences = [_evidence(doc_id, f"Document '{attachment.path}' is a repair estimate.", _ref(attachment, extracted),
                           CONFIDENCE_REGEX, document_type="repair_estimate", title_found=parsed.title_found, **common)]
    for name in (*REQUIRED_FIELDS, "reference", "vehicle"):
        base_id = f"ev-pdf-estimate-{name}{suffix}"
        ref = _ref(attachment, extracted, LABEL_TEXT[name])
        values = parsed.fields.get(name, [])
        if not values:
            if name in REQUIRED_FIELDS:
                evidences.append(_failed(base_id, f"The repair estimate field '{LABEL_TEXT[name]}' was not found.",
                                         ref, "label not found", field=name, **common))
            continue
        for k, fv in enumerate(values, start=1):
            evidence_id = base_id if k == 1 else f"{base_id}-v{k}"
            if fv.error:
                evidences.append(_failed(evidence_id, f"The repair estimate field '{LABEL_TEXT[name]}' "
                                         f"could not be parsed ('{fv.raw}').", ref, fv.error,
                                         field=name, raw_value=fv.raw, **common))
                continue
            text, attributes = _field_fact(name, fv)
            evidences.append(_evidence(evidence_id, text, ref, CONFIDENCE_REGEX,
                                       raw_value=fv.raw, **attributes, **common))
    return evidences


def run(intake: IntakeResult) -> list[Evidence]:
    """Extract evidences from every usable document attachment, in claim order.

    Raises ``IntakeNotProcessableError`` if ``intake.can_proceed`` is false.
    Returns an empty list when the claim has no usable document (the missing
    repair estimate is reported by the form/policy agent).
    """
    require_processable(intake)
    evidences: list[Evidence] = []
    for n, attachment in enumerate(intake.usable_attachments(AttachmentKind.DOCUMENT), start=1):
        evidences += _document_evidences(attachment, "" if n == 1 else f"-d{n}")
    return evidences
