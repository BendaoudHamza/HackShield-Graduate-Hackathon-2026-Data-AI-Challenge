"""OCR for scanned PDFs: pypdfium2 renders pages, RapidOCR (ONNX, pip-only, no system binary) reads them.

Optional dependency group: ``pip install -e ".[ocr]"``. Without it, scanned PDFs end in ``extraction_failed``.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def _engine():
    from rapidocr_onnxruntime import RapidOCR

    return RapidOCR()


def ocr_pdf(path: Path, scale: float = 2.0) -> tuple[str, float]:
    """Return (text, mean confidence in [0, 1]). Lines are ordered top-to-bottom."""
    import numpy as np
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(path))
    lines, confs = [], []
    for page in pdf:
        image = page.render(scale=scale).to_pil().convert("RGB")
        result, _ = _engine()(np.asarray(image))
        for _box, text, conf in sorted(result or [], key=lambda r: (r[0][0][1], r[0][0][0])):
            lines.append(text)
            confs.append(float(conf))
    if not lines:
        raise RuntimeError("OCR found no text")
    return "\n".join(lines), sum(confs) / len(confs)
