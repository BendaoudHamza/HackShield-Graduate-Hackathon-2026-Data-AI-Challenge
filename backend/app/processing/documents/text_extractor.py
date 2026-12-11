"""Bounded local text extraction for prepared TXT and PDF attachments."""

from dataclasses import dataclass
from io import BytesIO

from pypdf import PdfReader

from app.processing.attachment_preparation import PreparedContent

MAX_PDF_PAGES = 20
MAX_DOCUMENT_TEXT_CHARS = 1_000_000
PDF_ROOT_RECOVERY_LIMIT = 2_000
PDF_XREF_MAXIMUM_ENTRIES = 100_000


@dataclass(frozen=True)
class PageText:
    page: int | None
    text: str


@dataclass(frozen=True)
class TextExtractionIssue:
    code: str
    message: str


@dataclass(frozen=True)
class DocumentText:
    pages: tuple[PageText, ...]
    complete: bool
    issues: tuple[TextExtractionIssue, ...] = ()

    @property
    def text(self) -> str:
        return "\n\n".join(page.text for page in self.pages)


def extract_document_text(prepared: PreparedContent) -> DocumentText:
    """Read reusable prepared TXT text or extract bounded text from a PDF."""
    if prepared.source_format == "txt":
        text = prepared.text_content
        if text is None or not text.strip():
            return DocumentText((), False, (TextExtractionIssue("empty_text", "Document contains no readable text."),))
        if len(text) > MAX_DOCUMENT_TEXT_CHARS:
            return DocumentText(
                (), False, (TextExtractionIssue("text_limit_exceeded", "Document text exceeds the supported limit."),)
            )
        return DocumentText((PageText(None, text),), True)

    if prepared.source_format != "pdf" or prepared.data is None:
        return DocumentText(
            (), False, (TextExtractionIssue("text_extraction_unsupported", "Local text extraction is unsupported for this format."),)
        )

    try:
        reader = PdfReader(
            BytesIO(prepared.data),
            strict=True,
            root_object_recovery_limit=PDF_ROOT_RECOVERY_LIMIT,
            xref_stream_maximum_entries=PDF_XREF_MAXIMUM_ENTRIES,
            xref_rebuild_maximum_entries=PDF_XREF_MAXIMUM_ENTRIES,
        )
        if reader.is_encrypted:
            return DocumentText(
                (), False, (TextExtractionIssue("encrypted_pdf", "Encrypted PDFs are not opened without a password."),)
            )
        page_count = len(reader.pages)
        if page_count == 0:
            return DocumentText((), False, (TextExtractionIssue("empty_pdf", "PDF contains no pages."),))
        if page_count > MAX_PDF_PAGES:
            return DocumentText(
                (), False, (TextExtractionIssue("pdf_page_limit_exceeded", "PDF exceeds the supported page limit."),)
            )

        pages: list[PageText] = []
        issues: list[TextExtractionIssue] = []
        total_chars = 0
        for index, page in enumerate(reader.pages):
            try:
                text = page.extract_text() or ""
            except Exception:
                issues.append(
                    TextExtractionIssue("pdf_page_text_failed", f"Text extraction failed on PDF page {index + 1}.")
                )
                pages.append(PageText(index + 1, ""))
                continue
            total_chars += len(text)
            if total_chars > MAX_DOCUMENT_TEXT_CHARS:
                return DocumentText(
                    (),
                    False,
                    (TextExtractionIssue("text_limit_exceeded", "Extracted PDF text exceeds the supported limit."),),
                )
            pages.append(PageText(index + 1, text))
            if len(text.strip()) < 20:
                issues.append(
                    TextExtractionIssue(
                        "pdf_text_incomplete",
                        f"PDF page {index + 1} contains too little extractable text to establish completeness.",
                    )
                )
        return DocumentText(tuple(pages), not issues, tuple(issues))
    except Exception:
        return DocumentText(
            (), False, (TextExtractionIssue("invalid_pdf", "PDF could not be safely parsed."),)
        )
