"""Local OCR engines (no network). Two engines, used in this order of preference:

  * RapidOCR (rapidocr_onnxruntime 1.2.x, or rapidocr >= 2) - pure pip install, ONNX models shipped inside the wheel,
                                       works on Windows without any binary. Returns text boxes
                                       with positions -> used for form LAYOUT reading (constat).
  * Tesseract (pytesseract + binary) - best for plain French text (accents) and Arabic (fra+ara).
                                       On Windows the binary is auto-detected in the usual
                                       install folders even when it is not on PATH.

`ocr_lines(image)` returns positioned lines, `ocr_text(image)` returns plain text.
Nothing is guessed: an engine that is missing simply is not used, and `status()` says why.
"""
from __future__ import annotations

import os
import shutil
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import OCR_LANGS

_WIN_TESSERACT = [
    Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Tesseract-OCR" / "tesseract.exe",
    Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Tesseract-OCR" / "tesseract.exe",
    Path(os.environ.get("LOCALAPPDATA", r"C:\Users\Default\AppData\Local")) / "Programs" / "Tesseract-OCR" / "tesseract.exe",
    Path(os.environ.get("LOCALAPPDATA", r"C:\Users\Default\AppData\Local")) / "Tesseract-OCR" / "tesseract.exe",
]


@dataclass
class Line:
    x: float
    y: float
    w: float
    h: float
    text: str
    conf: float

    @property
    def cy(self) -> float:
        return self.y + self.h / 2

    @property
    def x2(self) -> float:
        return self.x + self.w

    def to_dict(self) -> dict[str, Any]:
        return {"x": round(self.x), "y": round(self.y), "w": round(self.w), "h": round(self.h),
                "text": self.text, "conf": round(self.conf, 3)}


# ------------------------------------------------------------------ tesseract
_tess_cmd: str | None | bool = False  # False = not probed yet


def tesseract_cmd() -> str | None:
    global _tess_cmd
    if _tess_cmd is not False:
        return _tess_cmd  # type: ignore[return-value]
    cmd = os.environ.get("VERICLAIM_TESSERACT_CMD") or os.environ.get("TESSERACT_CMD") or shutil.which("tesseract")
    if not cmd:
        for p in _WIN_TESSERACT:
            if p.exists():
                cmd = str(p)
                break
    try:
        import pytesseract

        if cmd:
            pytesseract.pytesseract.tesseract_cmd = cmd
    except ImportError:
        cmd = None
    _tess_cmd = cmd
    return cmd


def tesseract_langs() -> set[str]:
    if not tesseract_cmd():
        return set()
    try:
        import pytesseract

        return set(pytesseract.get_languages(config=""))
    except Exception:  # noqa: BLE001
        return set()


def _tess_lang(wanted: str) -> str | None:
    have = tesseract_langs()
    langs = [lg for lg in wanted.split("+") if lg in have]
    return "+".join(langs) if langs else None


# ------------------------------------------------------------------ rapidocr
_rapid = None
_rapid_lock = threading.Lock()
_rapid_err: str | None = None


def _rapid_engine():
    global _rapid, _rapid_err
    if _rapid is not None or _rapid_err:
        return _rapid
    with _rapid_lock:
        if _rapid is None and not _rapid_err:
            try:
                from rapidocr_onnxruntime import RapidOCR

                _rapid = RapidOCR()
            except Exception as exc:  # noqa: BLE001
                try:  # newer package name (rapidocr >= 2), different output object
                    from rapidocr import RapidOCR as RapidOCR3

                    eng3 = RapidOCR3()

                    def _v3(img, _e=eng3):
                        o = _e(img)
                        boxes = [] if o.boxes is None else o.boxes
                        return [(b.tolist(), t, float(s)) for b, t, s in zip(boxes, o.txts or (), o.scores or ())], None
                    _rapid = _v3
                except Exception as exc3:  # noqa: BLE001
                    _rapid_err = f"{type(exc).__name__}: {exc} / rapidocr: {exc3}"
    return _rapid


def _to_rgb_array(img):
    import numpy as np
    from PIL import Image

    if isinstance(img, (str, Path)):
        img = Image.open(img)
    if isinstance(img, Image.Image):
        img = img.convert("RGB")
        return np.asarray(img)
    return img


def status() -> dict[str, Any]:
    eng = _rapid_engine()
    tc = tesseract_cmd()
    return {"rapidocr": {"available": eng is not None, "detail": "ok" if eng is not None else (_rapid_err or "absent")},
            "tesseract": {"available": bool(tc), "detail": tc or "binaire introuvable (optionnel)",
                          "langs": sorted(tesseract_langs())}}


def available() -> bool:
    return _rapid_engine() is not None or bool(tesseract_cmd())


# ------------------------------------------------------------------ API
def ocr_lines(img, engine: str = "auto") -> tuple[list[Line], str]:
    """Positioned text lines. Returns (lines, engine_name). Empty list if no engine works."""
    arr = _to_rgb_array(img)
    if engine in ("auto", "rapidocr"):
        eng = _rapid_engine()
        if eng is not None:
            try:
                res, _ = eng(arr[:, :, ::-1].copy())  # RapidOCR expects BGR like OpenCV
                lines = []
                for box, text, conf in res or []:
                    xs, ys = [p[0] for p in box], [p[1] for p in box]
                    lines.append(Line(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys), str(text).strip(),
                                      float(conf)))
                return [ln for ln in lines if ln.text], "rapidocr"
            except Exception:  # noqa: BLE001
                if engine == "rapidocr":
                    return [], "rapidocr"
    if engine in ("auto", "tesseract") and tesseract_cmd():
        import pytesseract
        from PIL import Image

        lang = _tess_lang("fra+eng") or None
        try:
            d = pytesseract.image_to_data(Image.fromarray(arr), lang=lang, output_type=pytesseract.Output.DICT,
                                          config="--psm 11")
        except Exception:  # noqa: BLE001
            return [], "tesseract"
        groups: dict[tuple, list[int]] = {}
        for i, t in enumerate(d["text"]):
            if str(t).strip():
                groups.setdefault((d["block_num"][i], d["par_num"][i], d["line_num"][i]), []).append(i)
        lines = []
        for idx in groups.values():
            x1 = min(d["left"][i] for i in idx)
            y1 = min(d["top"][i] for i in idx)
            x2 = max(d["left"][i] + d["width"][i] for i in idx)
            y2 = max(d["top"][i] + d["height"][i] for i in idx)
            conf = [float(d["conf"][i]) for i in idx if float(d["conf"][i]) >= 0]
            lines.append(Line(x1, y1, x2 - x1, y2 - y1, " ".join(str(d["text"][i]) for i in idx),
                              (sum(conf) / len(conf) / 100) if conf else 0.5))
        return lines, "tesseract"
    return [], "none"


def lines_to_text(lines: list[Line]) -> str:
    """Group positioned boxes into reading-order rows."""
    rows: list[list[Line]] = []
    for ln in sorted(lines, key=lambda l: l.cy):
        if rows and abs(rows[-1][0].cy - ln.cy) <= max(6.0, 0.5 * min(rows[-1][0].h, ln.h)):
            rows[-1].append(ln)
        else:
            rows.append([ln])
    return "\n".join("  ".join(l.text for l in sorted(r, key=lambda l: l.x)) for r in rows)


def ocr_text(img, langs: str | None = None, prefer: str = "tesseract") -> tuple[str, str]:
    """Plain text. Tesseract first for text documents (accents, Arabic), RapidOCR otherwise.
    Returns (text, engine)."""
    langs = langs or OCR_LANGS
    order = ("tesseract", "rapidocr") if prefer == "tesseract" else ("rapidocr", "tesseract")
    for eng in order:
        if eng == "tesseract" and tesseract_cmd():
            import pytesseract
            from PIL import Image

            lang = _tess_lang(langs) or _tess_lang("fra+eng")
            try:
                txt = pytesseract.image_to_string(Image.fromarray(_to_rgb_array(img)), lang=lang, config="--psm 6") \
                    if lang else pytesseract.image_to_string(Image.fromarray(_to_rgb_array(img)), config="--psm 6")
            except Exception:  # noqa: BLE001
                txt = ""
            if len(txt.strip()) >= 20:
                return txt, "tesseract"
        if eng == "rapidocr" and _rapid_engine() is not None:
            lines, _ = ocr_lines(img, "rapidocr")
            txt = lines_to_text(lines)
            if txt.strip():
                return txt, "rapidocr"
    return "", "none"
