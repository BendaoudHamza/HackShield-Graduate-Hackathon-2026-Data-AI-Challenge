"""OCR fallback for scanned estimate attachments.

RapidOCR runs on CPU through ONNX and is an optional dependency. OCR lines often lose
spaces between words and confuse digits with letters; a numeric-repair pass fixes the
common cases (``185o`` → ``1850``) before field parsing.
"""

from __future__ import annotations

import re
from pathlib import Path

from vericlaim.agents.common import fold_text

_DIGIT_CONFUSIONS = str.maketrans(
    {"o": "0", "O": "0", "l": "1", "I": "1", "S": "5", "B": "8"}
)
_NUMERIC_TOKEN = re.compile(r"\d[\doOlISB.,]*")

_DOCUMENT_MARKERS = (
    "montant",
    "devis",
    "facture",
    "date",
    "reference",
    "vehicule",
    "total",
)

_ENGINE = None


def _engine():
    global _ENGINE
    if _ENGINE is None:
        from rapidocr_onnxruntime import RapidOCR

        _ENGINE = RapidOCR()
    return _ENGINE


def repair_numeric_confusions(text: str) -> str:
    """Repair letter/digit confusions inside numeric tokens only."""
    return _NUMERIC_TOKEN.sub(
        lambda match: match.group(0).translate(_DIGIT_CONFUSIONS),
        text,
    )


def extract_text(path: Path) -> tuple[str, list[str]]:
    """OCR an image attachment; returns text and notes."""
    try:
        engine = _engine()
    except ImportError:
        return "", ["ocr_backend_unavailable"]
    try:
        result, _elapsed = engine(str(path))
    except Exception as exc:  # backend/model failure must not abort the claim
        return "", [f"ocr_failed: {exc}"]
    lines = [
        str(item[1])
        for item in (result or [])
        if isinstance(item, (list, tuple)) and len(item) >= 2
    ]
    text = repair_numeric_confusions("\n".join(lines)).strip()
    return text, ([] if text else ["no_text_detected"])


def looks_like_estimate(text: str) -> bool:
    """Whether OCR text plausibly belongs to a repair estimate document."""
    folded = fold_text(text)
    compact = folded.replace(" ", "")
    hits = sum(
        1
        for marker in _DOCUMENT_MARKERS
        if marker in folded or marker in compact
    )
    return hits >= 2
