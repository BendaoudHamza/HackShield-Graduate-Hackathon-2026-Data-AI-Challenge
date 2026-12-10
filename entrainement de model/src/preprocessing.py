"""Image letterboxing, bounding-box sanitization, augmentations, and normalization."""

from __future__ import annotations

from typing import Any

import numpy as np
from PIL import Image, ImageEnhance

DEFAULT_MEAN = (0.0, 0.0, 0.0)
DEFAULT_STD = (1.0, 1.0, 1.0)


def nms_boxes_numpy(
    boxes_xyxy: np.ndarray,
    scores: np.ndarray,
    *,
    iou_threshold: float = 0.45,
    class_ids: np.ndarray | None = None,
    class_agnostic: bool = False,
) -> np.ndarray:
    """Run deterministic pure-NumPy Greedy Non-Maximum Suppression (CPU-safe, zero deps)."""
    if len(boxes_xyxy) == 0 or len(scores) == 0:
        return np.zeros((0,), dtype=np.int64)

    boxes = np.asarray(boxes_xyxy, dtype=np.float32).reshape(-1, 4)
    sc = np.asarray(scores, dtype=np.float32).reshape(-1)
    if class_ids is not None and not class_agnostic:
        cls_arr = np.asarray(class_ids, dtype=np.int64).reshape(-1)
        # Offset coordinates per class cleanly so distinct classes never suppress each other
        max_coord = float(np.max(boxes)) + 100.0 if boxes.size else 1000.0
        offsets = (cls_arr.astype(np.float32) * max_coord)[:, None]
        work_boxes = boxes + offsets
    else:
        work_boxes = boxes

    x1 = work_boxes[:, 0]
    y1 = work_boxes[:, 1]
    x2 = work_boxes[:, 2]
    y2 = work_boxes[:, 3]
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
        iou = inter / union
        order = rest[iou <= float(iou_threshold)]
    return np.asarray(keep, dtype=np.int64)


def sanitize_boxes(
    boxes: np.ndarray,
    labels: np.ndarray,
    width: int,
    height: int,
    *,
    min_box_size: float = 4.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Clip boxes to [0, width] x [0, height] and drop invalid or tiny degenerate boxes."""
    if boxes.size == 0 or labels.size == 0:
        return np.zeros((0, 4), dtype=np.float32), np.zeros((0,), dtype=np.int64)

    arr = np.asarray(boxes, dtype=np.float32).reshape(-1, 4).copy()
    lbl = np.asarray(labels, dtype=np.int64).reshape(-1).copy()

    arr[:, 0] = np.clip(arr[:, 0], 0.0, float(width))
    arr[:, 1] = np.clip(arr[:, 1], 0.0, float(height))
    arr[:, 2] = np.clip(arr[:, 2], 0.0, float(width))
    arr[:, 3] = np.clip(arr[:, 3], 0.0, float(height))

    widths = arr[:, 2] - arr[:, 0]
    heights = arr[:, 3] - arr[:, 1]
    keep = (widths >= float(min_box_size)) & (heights >= float(min_box_size))
    return arr[keep], lbl[keep]


def letterbox_resize_with_boxes(
    image: Image.Image,
    boxes: np.ndarray | None = None,
    *,
    target_size: int = 320,
    pad_value: int = 114,
) -> tuple[Image.Image, np.ndarray, dict[str, float]]:
    """Resize image preserving aspect ratio on a square canvas and transform XYXY boxes."""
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

    if boxes is None or len(boxes) == 0:
        out_boxes = np.zeros((0, 4), dtype=np.float32)
    else:
        arr = np.asarray(boxes, dtype=np.float32).reshape(-1, 4).copy()
        arr[:, [0, 2]] = arr[:, [0, 2]] * scale + float(pad_x)
        arr[:, [1, 3]] = arr[:, [1, 3]] * scale + float(pad_y)
        out_boxes = arr

    meta = {
        "orig_w": float(orig_w),
        "orig_h": float(orig_h),
        "target_size": float(target_size),
        "scale": float(scale),
        "pad_x": float(pad_x),
        "pad_y": float(pad_y),
    }
    return canvas, out_boxes, meta


def unproject_boxes(
    boxes: np.ndarray,
    meta: dict[str, float],
) -> np.ndarray:
    """Project predicted boxes in letterbox coordinates back to original image pixel space."""
    if boxes is None or len(boxes) == 0:
        return np.zeros((0, 4), dtype=np.float32)
    arr = np.asarray(boxes, dtype=np.float32).reshape(-1, 4).copy()
    scale = max(float(meta["scale"]), 1e-8)
    pad_x = float(meta["pad_x"])
    pad_y = float(meta["pad_y"])
    orig_w = float(meta["orig_w"])
    orig_h = float(meta["orig_h"])

    arr[:, [0, 2]] = np.clip((arr[:, [0, 2]] - pad_x) / scale, 0.0, orig_w)
    arr[:, [1, 3]] = np.clip((arr[:, [1, 3]] - pad_y) / scale, 0.0, orig_h)
    return arr


def apply_training_augmentations(
    image: Image.Image,
    boxes: np.ndarray,
    *,
    horizontal_flip_prob: float = 0.5,
    brightness_jitter: float = 0.15,
    contrast_jitter: float = 0.15,
    rng: np.random.Generator | None = None,
) -> tuple[Image.Image, np.ndarray]:
    """Apply label-safe horizontal flip and mild photometric jitter on CPU."""
    gen = rng if rng is not None else np.random.default_rng()
    aug_img = image
    aug_boxes = (
        np.asarray(boxes, dtype=np.float32).reshape(-1, 4).copy()
        if boxes is not None and len(boxes) > 0
        else np.zeros((0, 4), dtype=np.float32)
    )

    if gen.random() < horizontal_flip_prob:
        w, _ = aug_img.size
        aug_img = aug_img.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        if len(aug_boxes) > 0:
            old_x1 = aug_boxes[:, 0].copy()
            old_x2 = aug_boxes[:, 2].copy()
            aug_boxes[:, 0] = float(w) - old_x2
            aug_boxes[:, 2] = float(w) - old_x1

    if brightness_jitter > 0:
        factor = float(gen.uniform(max(0.2, 1.0 - brightness_jitter), 1.0 + brightness_jitter))
        aug_img = ImageEnhance.Brightness(aug_img).enhance(factor)

    if contrast_jitter > 0:
        factor = float(gen.uniform(max(0.2, 1.0 - contrast_jitter), 1.0 + contrast_jitter))
        aug_img = ImageEnhance.Contrast(aug_img).enhance(factor)

    return aug_img, aug_boxes


def normalize_image_array(
    image: Image.Image,
    *,
    mean: tuple[float, float, float] = DEFAULT_MEAN,
    std: tuple[float, float, float] = DEFAULT_STD,
) -> np.ndarray:
    """Convert PIL RGB image to float32 CHW array normalized by channel mean and std."""
    arr = np.asarray(image.convert("RGB"), dtype=np.float32) / 255.0
    m = np.asarray(mean, dtype=np.float32).reshape(1, 1, 3)
    s = np.asarray(std, dtype=np.float32).reshape(1, 1, 3)
    norm = (arr - m) / s
    return np.transpose(norm, (2, 0, 1)).astype(np.float32)


def preprocess_for_inference(
    image: Image.Image,
    pre_cfg: dict[str, Any],
    *,
    image_size_override: int | None = None,
) -> tuple[np.ndarray, dict[str, float], Image.Image]:
    """Preprocess one raw image cleanly into (1, 3, H, W) tensor and letterbox metadata."""
    target_size = int(
        image_size_override if image_size_override is not None else pre_cfg.get("image_size", 640)
    )
    pad_value = int(pre_cfg.get("pad_value", 114))
    mean_raw = pre_cfg.get("normalize_mean", list(DEFAULT_MEAN))
    std_raw = pre_cfg.get("normalize_std", list(DEFAULT_STD))
    mean = (float(mean_raw[0]), float(mean_raw[1]), float(mean_raw[2]))
    std = (float(std_raw[0]), float(std_raw[1]), float(std_raw[2]))

    canvas, _, meta = letterbox_resize_with_boxes(
        image,
        boxes=None,
        target_size=target_size,
        pad_value=pad_value,
    )
    chw = normalize_image_array(canvas, mean=mean, std=std)
    return np.expand_dims(chw, axis=0), meta, canvas
