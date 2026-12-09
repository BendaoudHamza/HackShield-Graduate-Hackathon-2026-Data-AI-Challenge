"""Recognize scanned pages locally with MuPDF's Tesseract engine."""

import os
from pathlib import Path

import pymupdf


def recognize_pages(path, pages, *, check_mixed=False):
    recognized = []
    local_data = Path(__file__).resolve().parents[1] / "data/raw/tessdata"
    tessdata = os.getenv("TESSDATA_PREFIX") or (str(local_data) if local_data.is_dir() else None)
    with pymupdf.open(path) as document:
        for index, text in enumerate(pages):
            page = document[index]
            if (text.strip() and not check_mixed) or not page.get_image_info():
                continue
            if page.rect.get_area() * (250 / 72) ** 2 > 20_000_000:
                raise ValueError("Page too large for OCR")
            textpage = page.get_textpage_ocr(
                full=True, dpi=250, language=os.getenv("VERICLAIM_OCR_LANG", "fra+eng"),
                tessdata=tessdata,
            )
            pages[index] = text + "\n" + page.get_text(textpage=textpage)
            recognized.append(index + 1)
    return recognized
