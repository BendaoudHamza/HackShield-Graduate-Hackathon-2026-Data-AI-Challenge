"""Multilingual (FR/EN/AR) document & repair-estimate extraction specialist agent."""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
import os
import re
import tempfile
import threading
from datetime import date, datetime
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from backend.agents._quality import evaluate_blur_gate
from backend.config import (
    PDF_DOC_EXTENSIONS,
    RASTER_DOC_EXTENSIONS,
    TEXT_DOC_EXTENSIONS,
)
from backend.schemas import ErrorState, EvidenceItem
from backend.utils import (
    canonical_damage_zones,
    is_finite_number,
    resolve_confined_path,
)

logger = logging.getLogger(__name__)

_SUPPORTED_EXTS = TEXT_DOC_EXTENSIONS | PDF_DOC_EXTENSIONS | RASTER_DOC_EXTENSIONS
_NATIVE_TEXT_MIN_CHARS = 30
_MAX_SCANNED_PAGES = 3

_ARABIC_RE = re.compile(
    r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]"
)
_FRENCH_CUE_RE = re.compile(
    r"\b(?:montant|devis|vehicule|véhicule|portiere|portière|aile|avant|gauche|droit|du|le|la|les|pour|avec|sans)\b",
    re.IGNORECASE,
)
_ENGLISH_CUE_RE = re.compile(
    r"\b(?:estimate|repair|vehicle|amount|total|front|left|right|rear|fender|bumper|door|the|for|with|without)\b",
    re.IGNORECASE,
)

_PRIMARY_AMOUNT_RE = re.compile(
    r"(?:montant[ \t]+total(?:[ \t]+ttc)?|total[ \t]+ttc|estimated[ \t]+amount|"
    r"المبلغ[ \t]+الإجمالي)[ \t]*[:\-]?[ \t]*"
    r"(\d[\d \t\u00a0\u202f.,]*)[ \t]*(EUR|€|MAD|DH|د\.م\.?|د\.م)?",
    re.IGNORECASE,
)
_SECONDARY_AMOUNT_RE = re.compile(
    r"(?:montant|total|amount|estimated[ \t]+cost|الإجمالي|المبلغ)[ \t]*[:\-]?[ \t]*"
    r"(\d[\d \t\u00a0\u202f.,]*)[ \t]*(EUR|€|MAD|DH|د\.م\.?|د\.م)?",
    re.IGNORECASE,
)
_CURRENCY_AMOUNT_RE = re.compile(
    r"(\d[\d \t\u00a0\u202f.,]*)[ \t]*(EUR|€|MAD|DH|د\.م\.?)\b",
    re.IGNORECASE,
)
_LABELED_DATE_RE = re.compile(
    r"(?:date\s+du\s+devis|estimate\s+date|date|تاريخ\s+العرض|تاريخ)\s*[:\-]?\s*"
    r"(\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{4})",
    re.IGNORECASE,
)
_ANY_DATE_RE = re.compile(
    r"\b(\d{4}-\d{1,2}-\d{1,2}|\d{1,2}/\d{1,2}/\d{4})\b"
)
_MONTH_MAP: dict[str, int] = {
    "janvier": 1, "january": 1,
    "février": 2, "fevrier": 2, "february": 2,
    "mars": 3, "march": 3,
    "avril": 4, "april": 4,
    "mai": 5, "may": 5,
    "juin": 6, "june": 6,
    "juillet": 7, "july": 7,
    "août": 8, "aout": 8, "august": 8,
    "septembre": 9, "september": 9,
    "octobre": 10, "october": 10,
    "novembre": 11, "november": 11,
    "décembre": 12, "decembre": 12, "december": 12,
}
_MONTH_DATE_RE = re.compile(
    rf"(?<!\d)(\d{{1,2}})\s*({'|'.join(_MONTH_MAP)})\s*(\d{{4}})(?!\d)",
    re.IGNORECASE,
)
_ZONE_LINE_RE = re.compile(
    r"(?:zone\s+endommagee|zone\s+endommagée|damage\s+zone|zone\s+de\s+dommage|zone|المنطقة)"
    r"\s*[:\-]\s*([^\r\n]+)",
    re.IGNORECASE,
)
_REFERENCE_RE = re.compile(
    r"(?:reference|r[eé]f[eé]rence|ref|المرجع)\s*(?:sinistre|dossier|client)?\s*[:#\-]?\s*"
    r"((?=[A-Z0-9_-]*\d)[A-Z0-9][A-Z0-9_-]{2,})",
    re.IGNORECASE,
)
_FALLBACK_REF_RE = re.compile(r"\b(DEV-\d+)\b", re.IGNORECASE)

_OCR_LOCK = threading.Lock()
_OCR_ENGINES: dict[str, Any] = {}


def _detect_script(text: str) -> str:
    if not text or not text.strip():
        return "unknown"
    arabic_count = len(_ARABIC_RE.findall(text))
    latin_count = len(re.findall(r"[A-Za-zÀ-ÿ]", text))
    total = arabic_count + latin_count
    if total == 0:
        return "unknown"
    ar_ratio = arabic_count / total
    if ar_ratio > 0.30 and latin_count < 15:
        return "ar"
    if ar_ratio > 0.05:
        return "mixed"
    fr_hits = len(_FRENCH_CUE_RE.findall(text)) + len(
        re.findall(r"[àâäéèêëîïôöùûüç]", text.lower())
    )
    en_hits = len(_ENGLISH_CUE_RE.findall(text))
    return "en" if en_hits > fr_hits else "fr"


def _normalize_numeric_token(cleaned: str) -> str | None:
    has_dot = "." in cleaned
    has_comma = "," in cleaned
    if has_dot and has_comma:
        if cleaned.rfind(",") > cleaned.rfind("."):
            return cleaned.replace(".", "").replace(",", ".")
        return cleaned.replace(",", "")
    if has_comma:
        if re.fullmatch(r"\d{1,3}(?:,\d{3})+", cleaned):
            return cleaned.replace(",", "")
        return cleaned.replace(",", ".") if cleaned.count(",") == 1 else None
    if has_dot:
        if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", cleaned):
            return cleaned.replace(".", "")
        return cleaned if cleaned.count(".") == 1 else None
    return cleaned


def _parse_localized_number(raw: str) -> float | None:
    cleaned = re.sub(r"[\s\u00a0\u202f]+", "", raw).strip(".,")
    if not cleaned or not re.fullmatch(r"\d+(?:[.,]\d+)*", cleaned):
        return None
    normalized = _normalize_numeric_token(cleaned)
    if normalized is None:
        return None
    try:
        val = float(normalized)
    except ValueError:
        return None
    return val if is_finite_number(val) and val >= 0.0 else None


def _normalize_currency(raw_curr: str | None) -> str:
    if not raw_curr:
        return "EUR"
    token = raw_curr.strip().upper().rstrip(".")
    if token in ("€", "EUR"):
        return "EUR"
    if token in ("MAD", "DH", "د.م"):
        return "MAD"
    return "EUR"


def _normalize_spaced_pdf_lines(text: str) -> str:
    """Collapse single-character spaced glyph lines emitted by some PDF generators."""
    normalized: list[str] = []
    for line in text.splitlines():
        tokens = [tok for tok in line.split(" ") if tok]
        if (
            len(tokens) >= 4
            and sum(len(tok) == 1 for tok in tokens) / len(tokens) >= 0.65
        ):
            normalized.append("".join(tokens))
        else:
            normalized.append(line)
    return "\n".join(normalized)


def _parse_date_to_iso(raw: str) -> str | None:
    token = raw.strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            parsed: date = datetime.strptime(token, fmt).date()
            return parsed.isoformat()
        except ValueError:
            continue
    return None


def _extract_amount(text: str) -> tuple[float | None, str]:
    """Extract total estimate amount, prioritizing labeled totals over line items."""
    for pattern in (_PRIMARY_AMOUNT_RE, _SECONDARY_AMOUNT_RE):
        matches = list(pattern.finditer(text))
        for match in reversed(matches):
            parsed = _parse_localized_number(match.group(1))
            if parsed is not None:
                return parsed, _normalize_currency(match.group(2))

    curr_match = _CURRENCY_AMOUNT_RE.search(text)
    if curr_match:
        parsed = _parse_localized_number(curr_match.group(1))
        if parsed is not None:
            return parsed, _normalize_currency(curr_match.group(2))
    return None, "EUR"


def _extract_estimate_date(text: str) -> str | None:
    date_match = _LABELED_DATE_RE.search(text) or _ANY_DATE_RE.search(text)
    if date_match:
        return _parse_date_to_iso(date_match.group(1))
    month_match = _MONTH_DATE_RE.search(text)
    if month_match:
        day = int(month_match.group(1))
        month_num = _MONTH_MAP[month_match.group(2).lower()]
        year = int(month_match.group(3))
        try:
            return date(year, month_num, day).isoformat()
        except ValueError:
            return None
    return None


def _extract_structured_fields(text: str) -> dict[str, Any]:
    text = _normalize_spaced_pdf_lines(text)
    amount_val, currency = _extract_amount(text)
    estimate_date = _extract_estimate_date(text)

    zone: str | None = None
    canonical_zones: list[str] = []
    zone_match = _ZONE_LINE_RE.search(text)
    if zone_match:
        raw_zone = zone_match.group(1).strip(" .;\t")
        if raw_zone:
            zone = raw_zone
            canonical_zones = sorted(canonical_damage_zones(raw_zone))
    else:
        inferred = canonical_damage_zones(text)
        if inferred:
            canonical_zones = sorted(inferred)
            zone = ", ".join(canonical_zones)

    reference: str | None = None
    ref_match = _REFERENCE_RE.search(text) or _FALLBACK_REF_RE.search(text)
    if ref_match:
        reference = ref_match.group(1).strip()

    return {
        "script": _detect_script(text),
        "estimated_amount": amount_val,
        "amount_eur": amount_val if currency == "EUR" else None,
        "currency": currency if amount_val is not None else None,
        "estimate_date": estimate_date,
        "zone": zone,
        "canonical_zones": canonical_zones,
        "reference": reference,
    }


def _resolve_doc_path(doc_path: str | None) -> tuple[Path | None, ErrorState | None]:
    resolved, err = resolve_confined_path(doc_path, allow_repo_files=True)
    return resolved, err  # type: ignore[return-value]


def _get_paddle_engine(lang_key: str) -> Any | None:
    models_base = os.getenv("PADDLEOCR_MODELS_DIR", "").strip()
    if not models_base:
        return None
    base_dir = Path(models_base)
    det_dir = base_dir / lang_key / "detection"
    rec_dir = base_dir / lang_key / "recognition"
    if not det_dir.is_dir() or not rec_dir.is_dir():
        return None
    with _OCR_LOCK:
        if lang_key in _OCR_ENGINES:
            return _OCR_ENGINES[lang_key]
        try:
            from paddleocr import PaddleOCR
        except ImportError:
            return None
        opts = {
            "text_detection_model_dir": str(det_dir),
            "text_recognition_model_dir": str(rec_dir),
            "device": "cpu",
            "use_doc_orientation_classify": False,
            "use_doc_unwarping": False,
            "use_textline_orientation": False,
            "show_log": False,
        }
        params = inspect.signature(PaddleOCR.__init__).parameters
        engine = PaddleOCR(**{k: v for k, v in opts.items() if k in params})
        _OCR_ENGINES[lang_key] = engine
        return engine


def _ocr_predict_on_path(engine: Any, image_path: str) -> list[tuple[str, float]]:
    """Run optional PaddleOCR 3.x (.predict) or 2.x (.ocr) and return (text, conf) pairs."""
    lines: list[tuple[str, float]] = []
    if hasattr(engine, "predict"):
        for res in engine.predict(input=image_path) or ():
            raw = getattr(res, "json", res)
            data = json.loads(raw) if isinstance(raw, str) else raw
            inner = data.get("res", data) if isinstance(data, dict) else {}
            texts = inner.get("rec_texts") or ()
            scores = inner.get("rec_scores") or ()
            for i, txt in enumerate(texts):
                if str(txt).strip():
                    conf = float(scores[i]) if i < len(scores) else 0.0
                    lines.append((str(txt).strip(), conf))
        return lines
    if hasattr(engine, "ocr"):
        for page in engine.ocr(image_path, cls=False) or ():
            lines.extend(
                (str(entry[1][0]).strip(), float(entry[1][1]))
                for entry in (page or ())
                if isinstance(entry, (list, tuple)) and len(entry) >= 2 and len(entry[1]) >= 2
            )
    return lines


def _run_paddleocr_on_image(
    image_bgr: np.ndarray,
) -> tuple[str, float, ErrorState | None]:
    passed, _, gray = evaluate_blur_gate(image_bgr)
    if not passed or gray is None:
        return "", 0.0, "low_quality"
    fr_engine, ar_engine = _get_paddle_engine("french"), _get_paddle_engine("arabic")
    if fr_engine is None and ar_engine is None:
        return "", 0.0, "extraction_failed"
    enhanced = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
        tmp_path = tmp.name
    try:
        cv2.imwrite(tmp_path, enhanced)
        ar_lines = _ocr_predict_on_path(ar_engine, tmp_path) if ar_engine else []
        if ar_lines and any(_ARABIC_RE.search(txt) for txt, _ in ar_lines):
            lines = (
                [*_ocr_predict_on_path(fr_engine, tmp_path), *ar_lines]
                if fr_engine
                else ar_lines
            )
        else:
            lines = _ocr_predict_on_path(fr_engine, tmp_path) if fr_engine else ar_lines
    except (OSError, RuntimeError, ValueError, TypeError) as exc:
        logger.warning("PaddleOCR inference failed: %s", exc)
        return "", 0.0, "extraction_failed"
    finally:
        Path(tmp_path).unlink(missing_ok=True)
    if not lines:
        return "", 0.0, "extraction_failed"
    confs = [c for _, c in lines if c > 0.0]
    avg_conf = round(sum(confs) / len(confs), 4) if confs else 0.70
    return "\n".join(txt for txt, _ in lines), min(max(avg_conf, 0.0), 1.0), None


def _build_evidence_id(doc_index: int) -> str:
    if doc_index <= 1:
        return "ev-pdf-estimate-amount"
    return f"ev-pdf-{doc_index:02d}-estimate-amount"


def _extract_text_from_txt(path: Path) -> tuple[str, float, str, ErrorState | None]:
    try:
        return path.read_text(encoding="utf-8-sig"), 0.98, "native_txt", None
    except (OSError, UnicodeDecodeError):
        return "", 0.0, "native_txt", "extraction_failed"


def _extract_text_from_pdf(path: Path) -> tuple[str, float, str, ErrorState | None]:
    try:
        import pymupdf
    except ImportError:
        return "", 0.0, "native_pdf", "extraction_failed"

    try:
        doc = pymupdf.open(str(path))
    except (RuntimeError, OSError, ValueError):
        return "", 0.0, "native_pdf", "extraction_failed"

    try:
        native_text = "\n".join(page.get_text() for page in doc).strip()
        if len(native_text) >= _NATIVE_TEXT_MIN_CHARS:
            return native_text, 0.95, "native_pdf", None

        page_texts: list[str] = []
        page_confs: list[float] = []
        for page in list(doc)[:_MAX_SCANNED_PAGES]:
            pix = page.get_pixmap(dpi=200)
            arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(
                pix.height, pix.width, pix.n
            )
            if pix.n == 4:
                bgr = cv2.cvtColor(arr, cv2.COLOR_RGBA2BGR)
            elif pix.n == 1:
                bgr = cv2.cvtColor(arr, cv2.COLOR_GRAY2BGR)
            else:
                bgr = cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)
            page_txt, page_conf, ocr_err = _run_paddleocr_on_image(bgr)
            if ocr_err is not None:
                return "", 0.0, "paddleocr_pdf", ocr_err
            if page_txt:
                page_texts.append(page_txt)
                page_confs.append(page_conf)
        avg_conf = sum(page_confs) / len(page_confs) if page_confs else 0.0
        return "\n".join(page_texts), avg_conf, "paddleocr_pdf", None
    finally:
        doc.close()


def _extract_text_from_raster(path: Path) -> tuple[str, float, str, ErrorState | None]:
    img_bgr = cv2.imread(str(path))
    if img_bgr is None:
        return "", 0.0, "paddleocr_image", "low_quality"
    text, confidence, ocr_err = _run_paddleocr_on_image(img_bgr)
    return text, confidence, "paddleocr_image", ocr_err


def _build_document_evidence(
    resolved: Path,
    doc_index: int,
    fields: dict[str, Any],
    *,
    method: str,
    confidence: float,
) -> EvidenceItem:
    summary_parts: list[str] = [
        f"Repair estimate {fields['reference']}"
        if fields["reference"]
        else "Repair document"
    ]
    if fields["estimated_amount"] is not None:
        summary_parts.append(
            f"reports {fields['estimated_amount']:.2f} {fields['currency']}"
        )
    if fields["estimate_date"] is not None:
        summary_parts.append(f"dated {fields['estimate_date']}")
    if fields["zone"] is not None:
        summary_parts.append(f"for zone '{fields['zone']}'")

    attrs: dict[str, Any] = {
        "extraction_method": method,
        "script": fields["script"],
        "estimated_amount": fields["estimated_amount"],
        "currency": fields["currency"],
        "canonical_zones": fields["canonical_zones"],
    }
    for key in ("amount_eur", "estimate_date", "zone", "reference"):
        if fields[key] is not None:
            attrs[key] = fields[key]

    return EvidenceItem(
        evidence_id=_build_evidence_id(doc_index),
        source_type="pdf",
        source_ref=resolved.name,
        claim=" ".join(summary_parts) + ".",
        confidence=round(min(max(confidence, 0.0), 1.0), 4),
        attributes=attrs,
    )


def _analyze_document_sync(
    doc_path: str | None,
    doc_index: int,
) -> tuple[list[EvidenceItem], ErrorState | None]:
    resolved, path_err = _resolve_doc_path(doc_path)
    if path_err is not None:
        return [], path_err
    if resolved is None:
        return [], None

    suffix = resolved.suffix.lower()
    if suffix not in _SUPPORTED_EXTS:
        return [], "invalid_input"
    if not resolved.is_file():
        return [], "extraction_failed"

    if suffix in TEXT_DOC_EXTENSIONS:
        text, confidence, method, err = _extract_text_from_txt(resolved)
    elif suffix in PDF_DOC_EXTENSIONS:
        text, confidence, method, err = _extract_text_from_pdf(resolved)
    else:
        text, confidence, method, err = _extract_text_from_raster(resolved)

    if err is not None or not text.strip():
        return [], err or "extraction_failed"

    fields = _extract_structured_fields(text)
    if (
        fields["estimated_amount"] is None
        and fields["estimate_date"] is None
        and fields["zone"] is None
    ):
        return [], "extraction_failed"

    item = _build_document_evidence(
        resolved, doc_index, fields, method=method, confidence=confidence
    )
    return [item], None


async def analyze_document(
    claim_id: str,
    doc_path: str | None,
    doc_index: int = 1,
) -> tuple[list[EvidenceItem], ErrorState | None]:
    """Extract structured findings from a .txt, .pdf, or scanned repair estimate."""
    del claim_id
    return await asyncio.to_thread(_analyze_document_sync, doc_path, doc_index)
