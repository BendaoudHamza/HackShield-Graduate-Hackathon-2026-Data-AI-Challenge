import base64
from io import BytesIO

import cairosvg
import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.processing.attachment_preparation import PreparedContent
from app.processing.documents.text_extractor import (
    MAX_PDF_PAGES,
    DocumentText,
    extract_document_text,
)


def _prepared_pdf(data: bytes) -> PreparedContent:
    return PreparedContent(
        source_ref="repair.pdf",
        source_format="pdf",
        source_mime_type="application/pdf",
        prepared_format="pdf",
        prepared_mime_type="application/pdf",
        data=data,
    )


def _image_only_pdf(text: str) -> bytes:
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="900" height="240">'
        '<rect width="100%" height="100%" fill="white"/>'
        f'<text x="30" y="80" font-size="28">{text}</text></svg>'
    ).encode()
    png = cairosvg.svg2png(bytestring=svg)
    data_uri = "data:image/png;base64," + base64.b64encode(png).decode("ascii")
    return cairosvg.svg2pdf(
        bytestring=(
            '<svg xmlns="http://www.w3.org/2000/svg" width="900" height="240">'
            f'<image width="900" height="240" href="{data_uri}"/></svg>'
        ).encode("ascii")
    )


def _pdf_with_pages(*pages: str, encrypted: bool = False) -> bytes:
    writer = PdfWriter()
    for page_text in pages:
        page = writer.add_blank_page(width=612, height=792)
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        font_ref = writer._add_object(font)
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})}
        )
        stream = DecodedStreamObject()
        escaped = page_text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream.set_data(f"BT /F1 10 Tf 40 750 Td ({escaped}) Tj ET".encode())
        page[NameObject("/Contents")] = writer._add_object(stream)
    if encrypted:
        writer.encrypt("synthetic-password")
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def test_reuses_prepared_txt_content_without_reading_files() -> None:
    content = PreparedContent(
        source_ref="estimate.txt",
        source_format="txt",
        source_mime_type="text/plain",
        prepared_format="txt",
        prepared_mime_type="text/plain",
        text_content="Reference: DEV-001",
    )
    result = extract_document_text(content)
    assert result == DocumentText((result.pages[0],), True)
    assert result.text == "Reference: DEV-001"
    assert result.pages[0].page is None


def test_extracts_digital_pdf_text_with_page_provenance() -> None:
    result = extract_document_text(
        _prepared_pdf(_pdf_with_pages("Reference DEV-001 and enough readable text.", "Grand Total 1850 EUR"))
    )
    assert result.complete
    assert [page.page for page in result.pages] == [1, 2]
    assert "Reference DEV-001" in result.pages[0].text
    assert "Grand Total 1850 EUR" in result.pages[1].text


def test_flags_scanned_mixed_and_empty_pdf_pages_as_incomplete() -> None:
    scanned = extract_document_text(_prepared_pdf(_pdf_with_pages("")))
    mixed = extract_document_text(
        _prepared_pdf(_pdf_with_pages("Reference DEV-001 and enough readable text.", ""))
    )
    assert not scanned.complete
    assert any(issue.code == "pdf_text_incomplete" for issue in scanned.issues)
    assert not mixed.complete
    assert len(mixed.pages) == 2


def test_actual_image_only_scanned_pdf_has_no_local_text() -> None:
    scanned = extract_document_text(_prepared_pdf(_image_only_pdf("Reference SCAN-401 Total 1175 EUR")))
    assert len(scanned.pages) == 1
    assert scanned.pages[0].text.strip() == ""
    assert not scanned.complete
    assert any(issue.code == "pdf_text_incomplete" for issue in scanned.issues)


def test_mixed_pdf_keeps_digital_text_and_marks_scanned_page_incomplete() -> None:
    writer = PdfWriter()
    writer.add_page(PdfReader(BytesIO(_pdf_with_pages("Reference DEV-404 and readable document text."))).pages[0])
    writer.add_page(PdfReader(BytesIO(_image_only_pdf("Total TTC 1400 EUR"))).pages[0])
    output = BytesIO()
    writer.write(output)

    mixed = extract_document_text(_prepared_pdf(output.getvalue()))
    assert len(mixed.pages) == 2
    assert "Reference DEV-404" in mixed.pages[0].text
    assert mixed.pages[1].text.strip() == ""
    assert not mixed.complete
    assert any(issue.code == "pdf_text_incomplete" for issue in mixed.issues)


def test_handles_corrupt_encrypted_and_empty_pdfs() -> None:
    corrupt = extract_document_text(_prepared_pdf(b"%PDF-broken"))
    encrypted = extract_document_text(_prepared_pdf(_pdf_with_pages("private text", encrypted=True)))
    empty = extract_document_text(_prepared_pdf(_pdf_with_pages()))
    assert corrupt.issues[0].code == "invalid_pdf"
    assert encrypted.issues[0].code == "encrypted_pdf"
    assert empty.issues[0].code == "empty_pdf"


def test_rejects_pdf_exceeding_page_limit_without_truncating() -> None:
    pages = tuple(f"Page {index} contains enough readable text." for index in range(MAX_PDF_PAGES + 1))
    result = extract_document_text(_prepared_pdf(_pdf_with_pages(*pages)))
    assert not result.complete
    assert result.pages == ()
    assert result.issues[0].code == "pdf_page_limit_exceeded"


def test_rejects_text_exceeding_supported_character_limit() -> None:
    content = PreparedContent(
        source_ref="large.txt",
        source_format="txt",
        source_mime_type="text/plain",
        prepared_format="txt",
        prepared_mime_type="text/plain",
        text_content="x" * 1_000_001,
    )
    result = extract_document_text(content)
    assert not result.complete
    assert result.issues[0].code == "text_limit_exceeded"
