"""Local text extraction: PyMuPDF for digital PDFs, local OCR (Tesseract or RapidOCR, see ocr.py)
for scanned PDFs and JPG/PNG. No network access."""
from __future__ import annotations

import io
from dataclasses import dataclass, field
from pathlib import Path

from .config import OCR_LANGS

TEXT_EXT = {".txt", ".md"}
PDF_EXT = {".pdf"}
IMAGE_EXT = {".jpg", ".jpeg", ".png"}
SUPPORTED_DOC_EXT = TEXT_EXT | PDF_EXT | IMAGE_EXT
MIN_DIGITAL_CHARS = 40  # below this a PDF page set is treated as scanned


class ExtractionError(RuntimeError):
    """Raised with a user-readable message when a document cannot be read."""


@dataclass
class ExtractedText:
    text: str
    method: str  # "plain-text" | "pymupdf" | "ocr" | "pymupdf+ocr"
    pages: int = 1
    warnings: list[str] = field(default_factory=list)


def ocr_available() -> bool:
    from . import ocr

    return ocr.available()


def _ocr_image(img) -> str:
    from . import ocr

    if not ocr.available():
        raise ExtractionError(
            "OCR indisponible : pip install rapidocr_onnxruntime (aucun binaire requis) ou installez Tesseract."
        )
    text, _ = ocr.ocr_text(img, OCR_LANGS)
    return text


def extract_text(path: str | Path) -> ExtractedText:
    p = Path(path)
    if not p.exists():
        raise ExtractionError(f"Fichier introuvable : {p.name}")
    ext = p.suffix.lower()
    if ext not in SUPPORTED_DOC_EXT:
        raise ExtractionError(f"Type de fichier non supporte : {ext or 'sans extension'}")

    if ext in TEXT_EXT:
        raw = p.read_bytes()
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode("latin-1")
        if "\x00" in text:
            raise ExtractionError("Fichier texte illisible (contenu binaire).")
        return ExtractedText(text=text, method="plain-text")

    if ext in IMAGE_EXT:
        from PIL import Image, UnidentifiedImageError

        try:
            img = Image.open(p)
            img.load()
        except (UnidentifiedImageError, OSError) as exc:
            raise ExtractionError(f"Image illisible : {exc}") from exc
        return ExtractedText(text=_ocr_image(img.convert("RGB")), method="ocr")

    # PDF
    try:
        import pymupdf as fitz  # PyMuPDF
    except ImportError as exc:
        raise ExtractionError("PyMuPDF manquant : pip install pymupdf") from exc
    try:
        doc = fitz.open(p)
    except Exception as exc:  # fitz raises several types on corrupt files
        raise ExtractionError(f"PDF illisible ou corrompu : {exc}") from exc
    if doc.needs_pass:
        raise ExtractionError("PDF protege par mot de passe.")
    with doc:
        digital = "\n".join(page.get_text("text") for page in doc)
        if len(digital.strip()) >= MIN_DIGITAL_CHARS:
            return ExtractedText(text=digital, method="pymupdf", pages=doc.page_count)
        # Scanned PDF -> rasterise each page and OCR it locally.
        from PIL import Image

        chunks = []
        for page in doc:
            pix = page.get_pixmap(dpi=200)
            chunks.append(_ocr_image(Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")))
        return ExtractedText(
            text="\n".join(chunks), method="pymupdf+ocr", pages=doc.page_count,
            warnings=["PDF sans couche texte : OCR local applique."],
        )
