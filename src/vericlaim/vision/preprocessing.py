"""Standalone pure-NumPy/OpenCV preprocessing, NMS, unpadded mask union, and polygon utilities."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np
from PIL import Image

DEFAULT_MEAN = (0.0, 0.0, 0.0)
DEFAULT_STD = (1.0, 1.0, 1.0)


@dataclass(slots=True, frozen=True)
class LetterboxMeta:
    """Geometric metadata mapping between original pixel coordinates and square letterbox."""

    orig_w: int
    orig_h: int
    target_size: int
    scale: float
    pad_x: int
    pad_y: int
    new_w: int
    new_h: int


def nms_boxes_numpy(
    boxes_xyxy: np.ndarray,
    scores: np.ndarray,
    *,
    iou_threshold: float = 0.45,
    class_ids: np.ndarray | None = None,
    class_agnostic: bool = False,
) -> np.ndarray:
    """Run deterministic pure-NumPy greedy Non-Maximum Suppression."""
    if len(boxes_xyxy) == 0 or len(scores) == 0:
        return np.zeros((0,), dtype=np.int64)

    boxes = np.asarray(boxes_xyxy, dtype=np.float32).reshape(-1, 4)
    sc = np.asarray(scores, dtype=np.float32).reshape(-1)
    if class_ids is not None and not class_agnostic:
        cls_arr = np.asarray(class_ids, dtype=np.int64).reshape(-1)
        max_coord = float(np.max(boxes)) + 100.0 if boxes.size else 1000.0
        work_boxes = boxes + (cls_arr.astype(np.float32) * max_coord)[:, None]
    else:
        work_boxes = boxes

    x1, y1, x2, y2 = work_boxes[:, 0], work_boxes[:, 1], work_boxes[:, 2], work_boxes[:, 3]
    areas = np.maximum(0.0, x2 - x1) * np.maximum(0.0, y2 - y1)
    order = sc.argsort()[::-1]

    keep: list[int] = []
    while order.size > 0:
        i = int(order[0])
        keep.append(i)
        if order.size == 1:
            break
        rest = order[1:]
        xx1 = np.maximum(x1[i], x1[rest])
        yy1 = np.maximum(y1[i], y1[rest])
        xx2 = np.minimum(x2[i], x2[rest])
        yy2 = np.minimum(y2[i], y2[rest])
        inter = np.maximum(0.0, xx2 - xx1) * np.maximum(0.0, yy2 - yy1)
        union = np.maximum(1e-8, areas[i] + areas[rest] - inter)
        order = rest[(inter / union) <= float(iou_threshold)]
    return np.asarray(keep, dtype=np.int64)


def letterbox_resize(
    image: Image.Image,
    *,
    target_size: int = 640,
    pad_value: int = 114,
) -> tuple[Image.Image, LetterboxMeta]:
    """Resize image preserving aspect ratio on a square padded canvas."""
    rgb = image.convert("RGB")
    orig_w, orig_h = rgb.size
    if orig_w <= 0 or orig_h <= 0:
        raise ValueError(f"Invalid image dimensions: {orig_w}x{orig_h}")

    scale = min(float(target_size) / float(orig_w), float(target_size) / float(orig_h))
    new_w = max(1, int(round(orig_w * scale)))
    new_h = max(1, int(round(orig_h * scale)))

    resized = rgb.resize((new_w, new_h), resample=Image.Resampling.BILINEAR)
    canvas = Image.new("RGB", (target_size, target_size), color=(pad_value, pad_value, pad_value))
    pad_x = (target_size - new_w) // 2
    pad_y = (target_size - new_h) // 2
    canvas.paste(resized, (pad_x, pad_y))

    meta = LetterboxMeta(
        orig_w=orig_w,
        orig_h=orig_h,
        target_size=target_size,
        scale=scale,
        pad_x=pad_x,
        pad_y=pad_y,
        new_w=new_w,
        new_h=new_h,
    )
    return canvas, meta


def preprocess_image(
    image: Image.Image,
    pre_cfg: dict[str, Any],
) -> tuple[np.ndarray, LetterboxMeta]:
    """Preprocess an image into float32 (1, 3, H, W) ONNX tensor + letterbox metadata."""
    target_size = int(pre_cfg.get("image_size", 640))
    pad_value = int(pre_cfg.get("pad_value", 114))
    mean_raw = pre_cfg.get("normalize_mean", list(DEFAULT_MEAN))
    std_raw = pre_cfg.get("normalize_std", list(DEFAULT_STD))
    mean = np.asarray(
        [float(mean_raw[0]), float(mean_raw[1]), float(mean_raw[2])], dtype=np.float32
    ).reshape(1, 1, 3)
    std = np.asarray(
        [float(std_raw[0]), float(std_raw[1]), float(std_raw[2])], dtype=np.float32
    ).reshape(1, 1, 3)

    canvas, meta = letterbox_resize(image, target_size=target_size, pad_value=pad_value)
    arr = (np.asarray(canvas, dtype=np.float32) / 255.0 - mean) / std
    chw = np.transpose(arr, (2, 0, 1)).astype(np.float32)
    return np.expand_dims(chw, axis=0), meta


def unproject_boxes(boxes_lb: np.ndarray, meta: LetterboxMeta) -> np.ndarray:
    """Convert letterbox XYXY boxes back to original pixel coordinates."""
    if boxes_lb.size == 0:
        return np.zeros((0, 4), dtype=np.float32)
    arr = np.asarray(boxes_lb, dtype=np.float32).reshape(-1, 4).copy()
    scale = max(meta.scale, 1e-8)
    arr[:, [0, 2]] = np.clip((arr[:, [0, 2]] - float(meta.pad_x)) / scale, 0.0, float(meta.orig_w))
    arr[:, [1, 3]] = np.clip((arr[:, [1, 3]] - float(meta.pad_y)) / scale, 0.0, float(meta.orig_h))
    return arr


def extract_normalized_polygons(
    roi_mask: np.ndarray,
    *,
    max_contours: int = 2,
    max_points: int = 24,
) -> list[list[list[float]]]:
    """Extract compact normalized [0..1] polygon contours from a valid unpadded binary mask."""
    roi_h, roi_w = roi_mask.shape[:2]
    if roi_h <= 0 or roi_w <= 0 or not np.any(roi_mask):
        return []

    contours, _ = cv2.findContours(
        roi_mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
    )
    if not contours:
        return []

    sorted_contours = sorted(contours, key=cv2.contourArea, reverse=True)[:max_contours]
    polygons: list[list[list[float]]] = []
    for cnt in sorted_contours:
        area = float(cv2.contourArea(cnt))
        if area < 4.0:
            continue
        peri = float(cv2.arcLength(cnt, True))
        eps = max(1.0, 0.015 * peri)
        approx = cv2.approxPolyDP(cnt, eps, True).reshape(-1, 2)
        if len(approx) < 3:
            continue
        if len(approx) > max_points:
            step = max(1, len(approx) // max_points)
            approx = approx[::step][:max_points]
        poly = [
            [
                round(float(np.clip(x / max(1, roi_w), 0.0, 1.0)), 4),
                round(float(np.clip(y / max(1, roi_h), 0.0, 1.0)), 4),
            ]
            for x, y in approx
        ]
        if len(poly) >= 3:
            polygons.append(poly)
    return polygons


def compute_unpadded_mask_union(
    instance_masks_lb: np.ndarray,
    meta: LetterboxMeta,
    *,
    extract_polygons: bool = True,
) -> tuple[list[int], list[float], list[list[list[list[float]]]], int, float]:
    """Crop away letterbox padding, compute per-instance areas + non-overlapping union ratio.

    Returns (per_instance_orig_px, per_instance_area_ratios, per_instance_polygons,
             total_union_orig_px, total_union_ratio).
    """
    orig_total_px = max(1, meta.orig_w * meta.orig_h)
    roi_x1 = max(0, meta.pad_x)
    roi_y1 = max(0, meta.pad_y)
    roi_x2 = min(meta.target_size, meta.pad_x + meta.new_w)
    roi_y2 = min(meta.target_size, meta.pad_y + meta.new_h)
    roi_w = max(1, roi_x2 - roi_x1)
    roi_h = max(1, roi_y2 - roi_y1)
    roi_total_px = max(1, roi_w * roi_h)

    if len(instance_masks_lb) == 0:
        return [], [], [], 0, 0.0

    union_roi = np.zeros((roi_h, roi_w), dtype=bool)
    per_px: list[int] = []
    per_ratio: list[float] = []
    per_polys: list[list[list[list[float]]]] = []

    for mask_lb in instance_masks_lb:
        m_roi = np.asarray(mask_lb[roi_y1:roi_y2, roi_x1:roi_x2], dtype=bool)
        union_roi |= m_roi
        ratio = float(np.sum(m_roi)) / float(roi_total_px)
        px_orig = int(round(ratio * orig_total_px))
        per_px.append(px_orig)
        per_ratio.append(round(ratio, 6))
        per_polys.append(extract_normalized_polygons(m_roi) if extract_polygons else [])

    union_ratio = float(np.sum(union_roi)) / float(roi_total_px)
    union_orig_px = min(orig_total_px, int(round(union_ratio * orig_total_px)))
    return per_px, per_ratio, per_polys, union_orig_px, round(union_ratio, 6)
