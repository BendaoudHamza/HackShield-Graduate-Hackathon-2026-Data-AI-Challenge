"""OCR fallback for the document agent: Tesseract through pytesseract.

Only used when a PDF page has no usable digital text (scanned page). The
Tesseract engine is an external program: ``pip install pytesseract`` does not
install it. Its path can be set with ``TESSERACT_CMD`` (useful on Windows) and
its languages with ``VERICLAIM_OCR_LANG`` (default ``fra+eng``: the estimates
are in French). When Tesseract is missing or fails, a clear ``OcrError`` is
raised and the caller reports the document as ``extraction_failed``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


class OcrError(Exception):
    """OCR could not be run or failed on this image."""


class OcrUnavailableError(OcrError):
    """pytesseract or the Tesseract engine (or its language data) is not available."""


@dataclass(frozen=True)
class OcrResult:
    text: str
    confidence: float  # mean Tesseract word confidence, 0..1; 0.0 when no word was recognised
    words: int


def _pytesseract(tesseract_cmd: str | None) -> Any:
    try:
        import pytesseract
    except ImportError as exc:  # optional at runtime: the rest of the pipeline works without OCR
        raise OcrUnavailableError("pytesseract is not installed") from exc
    if tesseract_cmd:
        pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
    return pytesseract


def ocr_image(image: Any, *, lang: str, tesseract_cmd: str | None = None, timeout: float = 60) -> OcrResult:
    """Run Tesseract on a PIL image and return its text, line by line, with a mean confidence."""
    pytesseract = _pytesseract(tesseract_cmd)
    try:
        data = pytesseract.image_to_data(image, lang=lang, output_type=pytesseract.Output.DICT, timeout=timeout)
    except pytesseract.TesseractNotFoundError as exc:
        raise OcrUnavailableError("Tesseract executable not found (install it or set TESSERACT_CMD)") from exc
    except pytesseract.TesseractError as exc:  # subclass of RuntimeError: must come first
        message = str(exc.message or exc).strip()
        if "traineddata" in message or "Failed loading language" in message:
            raise OcrUnavailableError(f"Tesseract language data '{lang}' is not installed") from exc
        raise OcrError(f"Tesseract failed: {message}") from exc
    except RuntimeError as exc:  # pytesseract raises a plain RuntimeError on timeout
        raise OcrError(f"Tesseract timed out after {timeout:g}s") from exc

    lines: dict[tuple[int, int, int], list[str]] = {}
    confidences: list[float] = []
    for i, word in enumerate(data.get("text", [])):
        word = (word or "").strip()
        if not word:
            continue
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        lines.setdefault(key, []).append(word)
        conf = float(data["conf"][i])
        if conf >= 0:  # -1 marks non-word boxes
            confidences.append(conf)
    text = "\n".join(" ".join(words) for _, words in sorted(lines.items()))
    confidence = round(sum(confidences) / len(confidences) / 100, 3) if confidences else 0.0
    return OcrResult(text=text, confidence=confidence, words=len(confidences))


def tesseract_available(tesseract_cmd: str | None = None) -> bool:
    """True when pytesseract and the Tesseract executable can be used."""
    try:
        pytesseract = _pytesseract(tesseract_cmd)
        pytesseract.get_tesseract_version()
    except Exception:
        return False
    return True


def available_languages(tesseract_cmd: str | None = None) -> set[str]:
    """Installed Tesseract languages (empty set when Tesseract is unavailable)."""
    try:
        return set(_pytesseract(tesseract_cmd).get_languages(config=""))
    except Exception:
        return set()
