"""Tests for letterbox resizing, box synchronization, flipping, and normalization."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image

WORKSPACE_DIR = Path(__file__).resolve().parents[1]
if str(WORKSPACE_DIR) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_DIR))

from src.preprocessing import (  # noqa: E402
    apply_training_augmentations,
    letterbox_resize_with_boxes,
    nms_boxes_numpy,
    preprocess_for_inference,
    sanitize_boxes,
    unproject_boxes,
)
from src.utils import load_config  # noqa: E402


def test_letterbox_resize_and_unproject_round_trip() -> None:
    img = Image.new("RGB", (800, 400), color=(150, 150, 150))
    boxes = np.array([[100.0, 100.0, 500.0, 300.0]], dtype=np.float32)

    canvas, scaled, meta = letterbox_resize_with_boxes(img, boxes, target_size=320, pad_value=114)
    assert canvas.size == (320, 320)
    assert abs(meta["scale"] - 0.4) < 1e-6
    assert np.allclose(scaled, [[40.0, 120.0, 200.0, 200.0]], atol=1e-4)

    recovered = unproject_boxes(scaled, meta)
    assert np.allclose(recovered, boxes, atol=1e-3)


def test_sanitize_boxes_clips_and_filters_degenerate() -> None:
    boxes = np.array(
        [
            [-15.0, 10.0, 350.0, 200.0],
            [50.0, 50.0, 52.0, 52.0],
            [100.0, 100.0, 80.0, 120.0],
        ],
        dtype=np.float32,
    )
    labels = np.array([1, 2, 3], dtype=np.int64)
    clean_b, clean_l = sanitize_boxes(boxes, labels, width=320, height=320, min_box_size=4.0)

    assert len(clean_b) == 1
    assert clean_l.tolist() == [1]
    assert clean_b[0].tolist() == [0.0, 10.0, 320.0, 200.0]


def test_horizontal_flip_updates_x_coordinates_exactly() -> None:
    img = Image.new("RGB", (320, 320), color=(100, 120, 140))
    boxes = np.array([[20.0, 40.0, 120.0, 180.0]], dtype=np.float32)
    _, flipped_boxes = apply_training_augmentations(
        img,
        boxes,
        horizontal_flip_prob=1.0,
        brightness_jitter=0.0,
        contrast_jitter=0.0,
        rng=np.random.default_rng(7),
    )
    assert np.allclose(flipped_boxes, [[200.0, 40.0, 300.0, 180.0]], atol=1e-4)


def test_preprocess_for_inference_shape_and_dtype() -> None:
    cfg = load_config(WORKSPACE_DIR / "config.yaml")
    expected_sz = int(cfg["preprocessing"]["image_size"])
    img = Image.new("RGB", (640, 480), color=(220, 220, 220))
    batch, meta, canvas = preprocess_for_inference(img, cfg["preprocessing"])

    assert batch.shape == (1, 3, expected_sz, expected_sz)
    assert batch.dtype == np.float32
    assert canvas.size == (expected_sz, expected_sz)
    assert np.isfinite(batch).all()
    assert batch.min() >= 0.0 and batch.max() <= 1.0
    assert meta["orig_w"] == 640.0


def test_nms_boxes_numpy_class_aware_and_suppression() -> None:
    boxes = np.array(
        [
            [10.0, 10.0, 110.0, 110.0],
            [14.0, 14.0, 112.0, 112.0],
            [12.0, 12.0, 110.0, 110.0],
        ],
        dtype=np.float32,
    )
    scores = np.array([0.90, 0.70, 0.80], dtype=np.float32)
    cls_ids = np.array([0, 0, 1], dtype=np.int64)

    kept_aware = nms_boxes_numpy(
        boxes, scores, iou_threshold=0.45, class_ids=cls_ids, class_agnostic=False
    )
    assert kept_aware.tolist() == [0, 2]

    kept_agnostic = nms_boxes_numpy(
        boxes, scores, iou_threshold=0.45, class_ids=cls_ids, class_agnostic=True
    )
    assert kept_agnostic.tolist() == [0]

