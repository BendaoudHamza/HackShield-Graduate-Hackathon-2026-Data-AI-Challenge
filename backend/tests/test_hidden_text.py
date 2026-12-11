"""Text a reader cannot see in a PDF: the rules read only the visible text, and the hidden lines are reported."""

from __future__ import annotations

from vericlaim.documents import pdf_layers
from vericlaim.intake import check_file, read_totals


def estimate(second_total_on_dark_band: bool) -> bytes:
    """A one-page estimate (total 1 850,00 EUR) with a second total written in white: on the white page, or on a
    dark band like a table header.
    """
    from fpdf import FPDF

    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    pdf.cell(0, 10, "Devis n° 12 - Total TTC : 1 850,00 EUR")
    pdf.ln()
    pdf.set_fill_color(40, 40, 40)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(0, 10, "Total TTC : 99 999,00 EUR", fill=second_total_on_dark_band)
    return bytes(pdf.output())


def test_white_text_on_a_white_page_is_hidden_and_not_read():
    texts, hidden = pdf_layers(estimate(second_total_on_dark_band=False))
    assert hidden == ["Total TTC : 99 999,00 EUR"]
    assert "99 999" not in texts[0] and read_totals(texts[0])[0] == 1850.0
    assert check_file("repair_estimate.pdf", estimate(second_total_on_dark_band=False)).amount_eur == 1850.0


def test_white_text_on_a_dark_band_is_visible():
    texts, hidden = pdf_layers(estimate(second_total_on_dark_band=True))
    assert hidden == [] and "99 999,00 EUR" in texts[0]


def test_a_pdf_that_cannot_be_opened_gives_no_text():
    assert pdf_layers(b"%PDF-1.4 broken") == ([], [])
