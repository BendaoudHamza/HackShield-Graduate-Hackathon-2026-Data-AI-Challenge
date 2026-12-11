"""Tests for estimate parsing and document processing."""

from decimal import Decimal
from pathlib import Path

import pytest

from vericlaim.agents.documents import (
    estimate_evidence,
    parse_estimate_text,
    process_estimate,
    process_scanned_estimate,
)
from vericlaim.agents.ocr import repair_numeric_confusions
from vericlaim.contracts.claim import Attachment, AttachmentKind
from vericlaim.contracts.errors import ErrorState


def _attachment(path: Path, kind: AttachmentKind) -> Attachment:
    return Attachment(
        path=path,
        relative_path=path.name,
        kind=kind,
        exists=path.is_file(),
        size_bytes=path.stat().st_size if path.is_file() else None,
    )


def _build_pdf(lines: list[str], with_text: bool = True) -> bytes:
    """Build a minimal single-page PDF with a Helvetica text layer."""
    if with_text:
        commands = ["BT", "/F1 12 Tf", "72 720 Td"]
        for index, line in enumerate(lines):
            if index:
                commands.append("0 -16 Td")
            escaped = (
                line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            )
            commands.append(f"({escaped}) Tj")
        commands.append("ET")
        stream = "\n".join(commands).encode("latin-1")
        contents = (
            f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream"
        )
    else:
        contents = b"<< /Length 0 >>\nstream\n\nendstream"

    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        contents,
    ]

    pdf = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for index, body in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf += f"{index} 0 obj\n".encode() + body + b"\nendobj\n"
    xref_offset = len(pdf)
    pdf += f"xref\n0 {len(objects) + 1}\n".encode()
    pdf += b"0000000000 65535 f \n"
    for offset in offsets:
        pdf += f"{offset:010d} 00000 n \n".encode()
    pdf += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_offset}\n%%EOF\n"
    ).encode()
    return bytes(pdf)


def test_parses_sample_estimate(sample_claim_dir):
    text = (sample_claim_dir / "repair-estimate.txt").read_text(encoding="utf-8")

    fields = parse_estimate_text(text)

    assert fields.reference == "dev-001"
    assert fields.vehicle == "modele fictif vc-01"
    assert fields.zone == "aile avant gauche et portiere avant gauche"
    assert fields.amount_eur == Decimal("1850.00")
    assert fields.date.isoformat() == "2026-11-18"
    assert fields.field_confidence["amount_eur"] == 0.92
    assert fields.notes == []


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("Montant total TTC : 1 850,00 €", Decimal("1850.00")),
        ("Montant total TTC: 1850 EUR", Decimal("1850.00")),
        ("Amount: 1,850.00 EUR", Decimal("1850.00")),
        ("montant 1850", Decimal("1850.00")),
        ("TOTAL TTC = 1.850", Decimal("1850.00")),
        ("Montant TTC: 999,90", Decimal("999.90")),
    ],
)
def test_parses_french_and_english_amounts(line, expected):
    assert parse_estimate_text(line).amount_eur == expected


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("Date du devis: 2026-11-18", "2026-11-18"),
        ("Date du devis: 18/11/2026", "2026-11-18"),
        ("date: 18.11.2026", "2026-11-18"),
        ("date du devis 18-11-2026", "2026-11-18"),
    ],
)
def test_parses_date_formats(line, expected):
    assert parse_estimate_text(line).date.isoformat() == expected


def test_unlabelled_amount_is_ignored():
    assert parse_estimate_text("1850 EUR").amount_eur is None


def test_unreadable_amount_is_noted():
    fields = parse_estimate_text("Montant total TTC: a determiner")

    assert fields.amount_eur is None
    assert any("amount" in note for note in fields.notes)


def test_evidence_entries_carry_attributes():
    fields = parse_estimate_text(
        "Montant total TTC: 1850 EUR\nDate du devis: 2026-11-18"
    )

    evidence = estimate_evidence(fields, "repair-estimate.txt", set())
    by_id = {entry.evidence_id: entry for entry in evidence}

    assert set(by_id) == {"ev-pdf-estimate-amount", "ev-pdf-estimate-date"}
    amount = by_id["ev-pdf-estimate-amount"]
    assert amount.attributes == {"amount_eur": 1850}
    assert amount.source_type.value == "pdf"
    assert amount.source_ref == "repair-estimate.txt"
    assert 0.0 <= amount.confidence <= 1.0


def test_repeated_estimates_get_suffixed_ids():
    fields = parse_estimate_text("Montant total TTC: 1850 EUR")
    taken: set[str] = set()

    first = estimate_evidence(fields, "a.txt", taken)
    second = estimate_evidence(fields, "b.txt", taken)

    assert first[0].evidence_id == "ev-pdf-estimate-amount"
    assert second[0].evidence_id == "ev-pdf-estimate-amount-2"


def test_processes_text_estimate(sample_claim_dir):
    attachment = _attachment(
        sample_claim_dir / "repair-estimate.txt", AttachmentKind.DOCUMENT
    )

    result = process_estimate(attachment, set())

    assert result.issues == []
    assert len(result.evidence) == 5
    assert result.fields.amount_eur == Decimal("1850.00")


def test_unreadable_text_document_reports_extraction_failure(tmp_path):
    path = tmp_path / "estimate.txt"
    path.write_bytes(b"\xff\xfe\x00 corrupted")

    result = process_estimate(_attachment(path, AttachmentKind.DOCUMENT), set())

    assert [issue.code for issue in result.issues] == ["estimate_unreadable"]
    assert result.issues[0].state is ErrorState.EXTRACTION_FAILED


def test_processes_pdf_with_text_layer(tmp_path):
    path = tmp_path / "estimate.pdf"
    path.write_bytes(
        _build_pdf(
            [
                "DEVIS DE REPARATION",
                "Montant total TTC: 1850 EUR",
                "Date du devis: 2026-11-18",
            ]
        )
    )

    result = process_estimate(_attachment(path, AttachmentKind.PDF), set())

    assert result.issues == []
    assert result.fields.amount_eur == Decimal("1850.00")
    assert result.fields.date.isoformat() == "2026-11-18"
    assert {entry.evidence_id for entry in result.evidence} == {
        "ev-pdf-estimate-amount",
        "ev-pdf-estimate-date",
    }


def test_pdf_without_text_layer_reports_extraction_failure(tmp_path):
    path = tmp_path / "scan.pdf"
    path.write_bytes(_build_pdf([], with_text=False))

    result = process_estimate(_attachment(path, AttachmentKind.PDF), set())

    assert [issue.code for issue in result.issues] == ["pdf_without_text_layer"]
    assert result.evidence == []


def test_document_without_fields_reports_extraction_failure(tmp_path):
    path = tmp_path / "empty.txt"
    path.write_text("bonjour", encoding="utf-8")

    result = process_estimate(_attachment(path, AttachmentKind.DOCUMENT), set())

    assert [issue.code for issue in result.issues] == ["estimate_fields_missing"]


def test_unsupported_attachment_kind(tmp_path):
    path = tmp_path / "statement.mp3"
    path.write_bytes(b"ID3")

    result = process_estimate(_attachment(path, AttachmentKind.AUDIO), set())

    assert [issue.code for issue in result.issues] == ["document_type_unsupported"]


def _scan_image(tmp_path: Path) -> Path:
    from PIL import Image, ImageDraw, ImageFont

    path = tmp_path / "scan.png"
    image = Image.new("RGB", (900, 300), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 34
    )
    draw.text((30, 40), "DEVIS DE REPARATION", font=font, fill="black")
    draw.text((30, 110), "Montant total TTC: 1850 EUR", font=font, fill="black")
    draw.text((30, 180), "Date du devis: 2026-11-18", font=font, fill="black")
    image.save(path)
    return path


def test_ocr_repairs_numeric_confusions():
    assert repair_numeric_confusions("Montant: 185o EUR") == "Montant: 1850 EUR"


def test_processes_scanned_estimate(tmp_path):
    pytest.importorskip("rapidocr_onnxruntime")
    path = _scan_image(tmp_path)

    result = process_scanned_estimate(_attachment(path, AttachmentKind.IMAGE), set())

    assert result.issues == []
    assert result.fields.amount_eur == Decimal("1850.00")
    assert result.fields.date.isoformat() == "2026-11-18"
    assert {
        entry.evidence_id for entry in result.evidence
    } >= {"ev-pdf-estimate-amount", "ev-pdf-estimate-date"}


def test_photo_without_document_text_is_not_a_scan(tmp_path):
    pytest.importorskip("rapidocr_onnxruntime")
    from PIL import Image

    path = tmp_path / "plain.png"
    Image.new("RGB", (200, 150), (150, 150, 150)).save(path)

    result = process_scanned_estimate(_attachment(path, AttachmentKind.IMAGE), set())

    assert result.evidence == []


def test_processes_scanned_pdf(tmp_path):
    pytest.importorskip("rapidocr_onnxruntime")
    pytest.importorskip("pypdfium2")
    from PIL import Image, ImageDraw, ImageFont

    path = tmp_path / "scan.pdf"
    image = Image.new("RGB", (900, 300), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 34
    )
    draw.text((30, 40), "DEVIS DE REPARATION", font=font, fill="black")
    draw.text((30, 110), "Montant total TTC: 1850 EUR", font=font, fill="black")
    draw.text((30, 180), "Date du devis: 2026-11-18", font=font, fill="black")
    image.save(path, "PDF")

    result = process_estimate(_attachment(path, AttachmentKind.PDF), set())

    assert result.issues == []
    assert result.fields.amount_eur == Decimal("1850.00")
    assert result.fields.date.isoformat() == "2026-11-18"
    assert "ev-pdf-estimate-amount" in {
        entry.evidence_id for entry in result.evidence
    }
