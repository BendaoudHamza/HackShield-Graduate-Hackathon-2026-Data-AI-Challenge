"""Multimodal image specialist: SVG parser, OpenCV quality gate, forensics, and YOLOv8n ONNX."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import threading
import time
from functools import lru_cache
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import onnxruntime as ort
from PIL import Image, UnidentifiedImageError

try:
    from defusedxml import ElementTree as ET
    from defusedxml.common import DefusedXmlException
except ImportError:  # pragma: no cover - fallback if defusedxml is absent
    import xml.etree.ElementTree as ET  # type: ignore[no-redef]

    class DefusedXmlException(Exception):  # type: ignore[no-redef]
        """Placeholder when defusedxml is unavailable."""

from backend.agents._quality import evaluate_blur_gate
from backend.config import RASTER_IMAGE_EXTENSIONS, get_yolo_model_path
from backend.schemas import ErrorState, EvidenceItem
from backend.utils import resolve_confined_path

logger = logging.getLogger(__name__)

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_INPUT_SIZE = 640
_NMS_IOU_THRESHOLD = 0.45
_YOLO_LOCK = threading.Lock()

_CLASS_THRESHOLDS: dict[str, float] = {
    "vo_kinh": 0.25,
    "mat_bo_phan": 0.25,
    "be_den": 0.25,
    "thung": 0.25,
    "mop_lom": 0.35,
    "rach": 0.35,
    "tray_son": 0.40,
}

_LABEL_MAP: dict[str, str] = {
    "vo_kinh": "broken_glass",
    "mat_bo_phan": "missing_part",
    "be_den": "broken_light",
    "thung": "puncture",
    "tray_son": "paint_scratch",
    "rach": "tear_crack",
    "mop_lom": "dent",
}

_STRUCTURAL_LABELS = {"broken_glass", "missing_part", "broken_light", "puncture"}

_SVG_NEGATIONS = (
    "aucun dommage notable",
    "sans dommage notable",
    "no notable damage",
    "intact",
    "intacte",
)


def _resolve_image_path(
    image_path: str | None,
) -> tuple[Path | None, ErrorState | None]:
    resolved, err = resolve_confined_path(image_path, allow_repo_files=True)
    return resolved, err  # type: ignore[return-value]


def _make_evidence_id(
    default_id: str,
    path: Path,
    image_index: int | None,
    *,
    suffix: str = "",
) -> str:
    if image_index is None:
        return default_id
    slug = re.sub(r"[^a-z0-9]+", "-", path.stem.lower()).strip("-") or "img"
    tail = f"-{suffix}" if suffix else ""
    return f"ev-img-{image_index:02d}-{slug}{tail}"


def _detect_svg_zone(combined_text: str, stem: str) -> str:
    text = f"{combined_text} {stem}".lower()
    if "portiere avant gauche" in text:
        return "portiere avant gauche"
    if "pare-chocs avant" in text or "front-bumper" in text or "front" in text:
        return "pare-chocs avant"
    if "left-side" in text or "lateral" in text or "gauche" in text or "left" in text:
        return "portiere avant gauche"
    if "rear-view" in text or "arriere" in text or "arrière" in text or "rear" in text:
        return "arriere"
    if "right" in text or "droite" in text:
        return "lateral droit"
    return "unspecified"


def _analyze_svg(
    path: Path,
    *,
    image_index: int | None = None,
) -> tuple[list[EvidenceItem], ErrorState | None]:
    try:
        root = ET.fromstring(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ET.ParseError, DefusedXmlException):
        return [], "extraction_failed"

    text_parts = [
        " ".join(elem.itertext()).strip()
        for elem in root.iter()
        if elem.tag.split("}")[-1] in {"title", "desc", "text"}
    ]
    combined = " ".join(part for part in text_parts if part)
    combined_lower = combined.lower()

    damage_zone = _detect_svg_zone(combined, path.stem)
    is_clear = any(phrase in combined_lower for phrase in _SVG_NEGATIONS)

    if is_clear:
        damage_type = "no_visible_damage"
        severity = "none"
        claim_text = (
            f"Synthetic SVG ({path.name}) for {damage_zone} shows no notable damage."
        )
    else:
        damage_type = (
            "lateral_impact"
            if any(
                k in combined_lower or k in path.stem.lower()
                for k in ("lateral", "left", "portiere")
            )
            else "collision_damage"
        )
        severity = "moderate"
        claim_text = (
            f"Synthetic SVG ({path.name}) depicts {damage_type.replace('_', ' ')} "
            f"on {damage_zone}."
        )

    item = EvidenceItem(
        evidence_id=_make_evidence_id("ev-img-svg-damage", path, image_index),
        source_type="image",
        source_ref=path.name,
        claim=claim_text,
        confidence=0.85,
        attributes={
            "parser": "svg",
            "damage_zone": damage_zone,
            "damage_type": damage_type,
            "zone": damage_zone,
            "severity": severity,
        },
    )
    return [item], None


def _compute_dhash_from_gray(gray: np.ndarray) -> str:
    """Compute a 64-bit difference hash directly from an already-decoded grayscale array."""
    small = cv2.resize(gray, (9, 8), interpolation=cv2.INTER_AREA).astype(np.int16)
    diff = small[:, 1:] > small[:, :-1]
    hash_int = sum(1 << i for i, bit in enumerate(diff.flatten()) if bit)
    return f"{hash_int:016x}"


def _read_has_exif(path: Path) -> bool:
    """Read EXIF header lazily without decoding raster pixels."""
    with Image.open(path) as pil_im:
        exif = pil_im.getexif()
        return bool(exif and len(exif) > 0)


@lru_cache(maxsize=2)
def _load_yolo_session_cached(
    onnx_path_str: str,
    classes_path_str: str,
) -> tuple[ort.InferenceSession, list[str], np.ndarray]:
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = min(4, os.cpu_count() or 1)
    opts.inter_op_num_threads = 1
    session = ort.InferenceSession(
        onnx_path_str, sess_options=opts, providers=["CPUExecutionProvider"]
    )
    class_names = json.loads(Path(classes_path_str).read_text(encoding="utf-8"))
    if not isinstance(class_names, list) or not all(
        isinstance(c, str) for c in class_names
    ):
        raise ValueError("Invalid class_names.json format")
    thresholds = np.array(
        [_CLASS_THRESHOLDS.get(name, 0.35) for name in class_names],
        dtype=np.float32,
    )
    return session, class_names, thresholds


def _load_yolo_session(
    onnx_path_str: str,
    classes_path_str: str,
) -> tuple[ort.InferenceSession, list[str], np.ndarray]:
    with _YOLO_LOCK:
        return _load_yolo_session_cached(onnx_path_str, classes_path_str)


def _resolve_model_paths() -> tuple[Path, Path]:
    onnx_path = get_yolo_model_path()
    classes_path = onnx_path.parent / "class_names.json"
    if not classes_path.exists():
        classes_path = _REPO_ROOT / "models" / "class_names.json"
    return onnx_path, classes_path


def _letterbox(
    image_bgr: np.ndarray,
    target_size: int = _INPUT_SIZE,
) -> tuple[np.ndarray, float, float, float]:
    h, w = image_bgr.shape[:2]
    scale = min(target_size / w, target_size / h)
    new_w = min(target_size, round(w * scale))
    new_h = min(target_size, round(h * scale))

    rgb = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)
    resized = (
        cv2.resize(rgb, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
        if (new_w, new_h) != (w, h)
        else rgb
    )

    pad_w = target_size - new_w
    pad_h = target_size - new_h
    left = pad_w // 2
    right = pad_w - left
    top = pad_h // 2
    bottom = pad_h - top

    padded = cv2.copyMakeBorder(
        resized,
        top,
        bottom,
        left,
        right,
        cv2.BORDER_CONSTANT,
        value=(114, 114, 114),
    )

    blob = np.ascontiguousarray(padded.transpose(2, 0, 1), dtype=np.float32) / 255.0
    return blob[np.newaxis, ...], scale, float(left), float(top)


def _nms_xyxy(
    boxes: np.ndarray,
    scores: np.ndarray,
    iou_threshold: float = _NMS_IOU_THRESHOLD,
) -> list[int]:
    if len(boxes) == 0:
        return []
    x1, y1, x2, y2 = boxes[:, 0], boxes[:, 1], boxes[:, 2], boxes[:, 3]
    areas = np.maximum(0.0, x2 - x1) * np.maximum(0.0, y2 - y1)
    order = scores.argsort()[::-1]
    keep: list[int] = []

    while order.size > 0:
        idx = int(order[0])
        keep.append(idx)
        if order.size == 1:
            break
        rest = order[1:]
        xx1 = np.maximum(x1[idx], x1[rest])
        yy1 = np.maximum(y1[idx], y1[rest])
        xx2 = np.minimum(x2[idx], x2[rest])
        yy2 = np.minimum(y2[idx], y2[rest])
        inter = np.maximum(0.0, xx2 - xx1) * np.maximum(0.0, yy2 - yy1)
        union = areas[idx] + areas[rest] - inter + 1e-6
        iou = inter / union
        order = rest[iou <= iou_threshold]

    return keep


def _postprocess_yolo(
    output: np.ndarray,
    class_names: list[str],
    class_thresholds: np.ndarray,
    *,
    orig_w: int,
    orig_h: int,
    scale: float,
    pad_left: float,
    pad_top: float,
) -> list[dict[str, Any]]:
    preds = np.squeeze(output, axis=0).T
    if preds.ndim != 2 or preds.shape[1] != 4 + len(class_names):
        return []

    boxes_xywh = preds[:, :4]
    class_scores = preds[:, 4:]
    class_ids = np.argmax(class_scores, axis=1)
    confidences = class_scores[np.arange(preds.shape[0]), class_ids]

    mask = confidences >= class_thresholds[class_ids]
    if not np.any(mask):
        return []

    sel_boxes = boxes_xywh[mask]
    sel_scores = confidences[mask]
    sel_cids = class_ids[mask]

    cx, cy, bw, bh = sel_boxes[:, 0], sel_boxes[:, 1], sel_boxes[:, 2], sel_boxes[:, 3]
    x1 = np.clip((cx - bw / 2.0 - pad_left) / scale, 0.0, float(orig_w))
    y1 = np.clip((cy - bh / 2.0 - pad_top) / scale, 0.0, float(orig_h))
    x2 = np.clip((cx + bw / 2.0 - pad_left) / scale, 0.0, float(orig_w))
    y2 = np.clip((cy + bh / 2.0 - pad_top) / scale, 0.0, float(orig_h))
    xyxy = np.stack([x1, y1, x2, y2], axis=1)

    detections: list[dict[str, Any]] = []
    for cid in np.unique(sel_cids):
        cls_mask = sel_cids == cid
        cls_boxes = xyxy[cls_mask]
        cls_scores = sel_scores[cls_mask]
        kept = _nms_xyxy(cls_boxes, cls_scores, _NMS_IOU_THRESHOLD)
        raw_label = class_names[int(cid)]
        eng_label = _LABEL_MAP.get(raw_label, raw_label)
        detections.extend(
            {
                "label": eng_label,
                "raw_label": raw_label,
                "confidence": round(float(cls_scores[k]), 4),
                "bbox_xyxy": [round(float(v), 1) for v in cls_boxes[k].tolist()],
            }
            for k in kept
        )

    detections.sort(key=lambda d: d["confidence"], reverse=True)
    return detections


def _analyze_raster(
    path: Path,
    *,
    image_index: int | None = None,
) -> tuple[list[EvidenceItem], ErrorState | None]:
    image_bgr = cv2.imread(str(path), cv2.IMREAD_COLOR)
    passed, blur_score, gray = evaluate_blur_gate(image_bgr)
    if not passed or image_bgr is None or gray is None:
        return [], "low_quality"

    orig_h, orig_w = image_bgr.shape[:2]
    dhash = _compute_dhash_from_gray(gray)
    try:
        has_exif = _read_has_exif(path)
    except (OSError, UnidentifiedImageError) as exc:
        logger.warning("Failed to inspect EXIF metadata for %s: %s", path.name, exc)
        return [], "low_quality"

    onnx_path, classes_path = _resolve_model_paths()
    if not onnx_path.is_file() or not classes_path.is_file():
        return [], "extraction_failed"

    try:
        session, class_names, class_thresholds = _load_yolo_session(
            str(onnx_path), str(classes_path)
        )
    except (OSError, ValueError, RuntimeError) as exc:
        logger.warning("Failed to load YOLOv8n ONNX session: %s", exc, exc_info=True)
        return [], "extraction_failed"

    blob, scale, pad_left, pad_top = _letterbox(image_bgr)
    input_name = session.get_inputs()[0].name

    t0 = time.perf_counter()
    outputs = session.run(None, {input_name: blob})
    inference_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    detections = _postprocess_yolo(
        outputs[0],
        class_names,
        class_thresholds,
        orig_w=orig_w,
        orig_h=orig_h,
        scale=scale,
        pad_left=pad_left,
        pad_top=pad_top,
    )

    base_attrs: dict[str, Any] = {
        "parser": "yolov8n_onnx",
        "detections": detections,
        "dhash": dhash,
        "has_exif": has_exif,
        "blur_score": round(blur_score, 2),
        "inference_ms": inference_ms,
    }

    if not detections:
        item = EvidenceItem(
            evidence_id=_make_evidence_id(
                "ev-img-yolo-none", path, image_index, suffix="none"
            ),
            source_type="image",
            source_ref=path.name,
            claim=(
                "No high-confidence visible vehicle damage detected; "
                "manual visual verification recommended."
            ),
            confidence=0.30,
            attributes={**base_attrs, "severity": "none"},
        )
        return [item], "needs_human_review"

    top_conf = detections[0]["confidence"]
    labels = {d["label"] for d in detections}
    severity = "severe" if (labels & _STRUCTURAL_LABELS) else "moderate"
    summary = ", ".join(f"{d['label']} ({d['confidence']:.2f})" for d in detections[:5])

    item = EvidenceItem(
        evidence_id=_make_evidence_id("ev-img-yolo-01", path, image_index),
        source_type="image",
        source_ref=path.name,
        claim=f"YOLOv8n detected {len(detections)} vehicle damage region(s): {summary}.",
        confidence=top_conf,
        attributes={**base_attrs, "severity": severity},
    )
    return [item], None


async def analyze_image(
    claim_id: str,
    image_path: str | None,
    *,
    image_index: int | None = None,
) -> tuple[list[EvidenceItem], ErrorState | None]:
    """Analyze a claim image (SVG or raster) and return EvidenceItems plus any error state."""
    del claim_id
    resolved, path_err = _resolve_image_path(image_path)
    if path_err is not None:
        return [], path_err
    if resolved is None:
        return [], None
    if not resolved.is_file():
        return [], "extraction_failed"

    suffix = resolved.suffix.lower()
    if suffix == ".svg":
        return await asyncio.to_thread(_analyze_svg, resolved, image_index=image_index)
    if suffix in RASTER_IMAGE_EXTENSIONS:
        return await asyncio.to_thread(_analyze_raster, resolved, image_index=image_index)
    return [], "invalid_input"
