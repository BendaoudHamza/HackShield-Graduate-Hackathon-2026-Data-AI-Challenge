"""OCR engines used by the Intelligent OCR Router.

Engines are optional and loaded lazily; an engine that is not installed
reports itself unavailable instead of failing the whole pipeline.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np


@dataclass
class OCRLine:
    text: str
    confidence: float
    bbox: list[float]  # [x0, y0, x1, y1] in pixels


@dataclass
class OCRResult:
    engine: str
    lines: list[OCRLine] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n".join(l.text for l in self.lines)

    @property
    def mean_confidence(self) -> float:
        return float(np.mean([l.confidence for l in self.lines])) if self.lines else 0.0


class OCRUnavailable(RuntimeError):
    pass


@lru_cache(maxsize=1)
def _rapidocr():
    try:
        from rapidocr_onnxruntime import RapidOCR  # Apache-2.0, PP-OCR models in ONNX
        from rapidocr_onnxruntime.utils import infer_engine
    except ImportError as exc:
        raise OCRUnavailable("rapidocr-onnxruntime non installé.") from exc
    # rapidocr 1.4 disables onnxruntime's CPU memory arena; with variable input
    # shapes (every page/line differs) this made inference ~13x slower here
    # (measured: 15.1 s vs 1.1 s for 4 detection passes). Re-enable it.
    original = infer_engine.OrtInferSession._init_sess_opts
    if not getattr(original, "_mm_patched", False):
        def _with_arena(config):
            opts = original(config)
            opts.enable_cpu_mem_arena = True
            return opts
        _with_arena._mm_patched = True  # type: ignore[attr-defined]
        infer_engine.OrtInferSession._init_sess_opts = staticmethod(_with_arena)
    return RapidOCR()


def rapidocr_available() -> bool:
    try:
        _rapidocr()
        return True
    except OCRUnavailable:
        return False


def run_rapidocr(image_rgb: np.ndarray) -> OCRResult:
    engine = _rapidocr()
    result, _ = engine(image_rgb)
    lines: list[OCRLine] = []
    for box, text, score in result or []:
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        lines.append(OCRLine(text=str(text), confidence=float(score), bbox=[min(xs), min(ys), max(xs), max(ys)]))
    # reading order: top-to-bottom, then left-to-right
    lines.sort(key=lambda l: (round(l.bbox[1] / 12), l.bbox[0]))
    return OCRResult(engine="rapidocr", lines=lines)
