"""Unit tests for YOLO11 ONNX tensor decoding, training CSV parsing, and isolated smoke logic."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

WORKSPACE_DIR = Path(__file__).resolve().parents[1]
if str(WORKSPACE_DIR) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_DIR))

from src.inference import decode_yolo_onnx_output, detections_to_vericlaim_payload  # noqa: E402
from src.train import parse_ultralytics_results_csv  # noqa: E402
from src.utils import get_yolo_to_vericlaim_id, load_class_mapping  # noqa: E402


def test_decode_yolo11_onnx_raw_tensor_transposes_filters_and_maps_classes() -> None:
    mapping = load_class_mapping(WORKSPACE_DIR / "configs" / "class_mapping.json")
    yolo_to_vc = get_yolo_to_vericlaim_id(mapping)
    num_classes = len(yolo_to_vc)

    # Synthetic raw Ultralytics ONNX shape: (1, 4 + 7, 8400)
    raw = np.zeros((1, 4 + num_classes, 8400), dtype=np.float32)

    # Anchor 10: broken_glass (yolo idx 2 -> id 3) center=(320,320), w=100, h=80, score=0.91
    raw[0, 0:4, 10] = [320.0, 320.0, 100.0, 80.0]
    raw[0, 4 + 2, 10] = 0.91

    # Anchor 11: overlapping duplicate broken_glass box with lower score -> suppressed by NMS
    raw[0, 0:4, 11] = [322.0, 322.0, 100.0, 80.0]
    raw[0, 4 + 2, 11] = 0.65

    # Anchor 20: scratch (yolo index 0 -> VeriClaim id 1) elsewhere, score=0.77
    raw[0, 0:4, 20] = [80.0, 90.0, 40.0, 20.0]
    raw[0, 4 + 0, 20] = 0.77

    # Anchor 30: sub-threshold noise -> filtered out
    raw[0, 0:4, 30] = [500.0, 500.0, 30.0, 30.0]
    raw[0, 4 + 1, 30] = 0.12

    boxes, labels, scores = decode_yolo_onnx_output(
        raw,
        num_classes=num_classes,
        score_threshold=0.25,
        iou_threshold=0.45,
        max_detections=50,
        yolo_to_vc_id=yolo_to_vc,
    )

    assert len(boxes) == 2
    assert labels.tolist() == [3, 1]  # broken_glass=3, scratch=1
    assert np.allclose(scores, [0.91, 0.77], atol=1e-4)
    assert np.allclose(boxes[0], [270.0, 280.0, 370.0, 360.0], atol=1e-3)

    # Empty output threshold check -> clean negative payload
    empty_b, empty_l, empty_s = decode_yolo_onnx_output(
        raw,
        num_classes=num_classes,
        score_threshold=0.99,
        iou_threshold=0.45,
        max_detections=50,
        yolo_to_vc_id=yolo_to_vc,
    )
    assert len(empty_b) == 0 and len(empty_l) == 0 and len(empty_s) == 0
    neg_vc = detections_to_vericlaim_payload([], image_width=800, image_height=600, mapping=mapping)
    assert neg_vc["damage_detected"] is False
    assert neg_vc["severity"] == "none"


def test_parse_ultralytics_results_csv_handles_padded_headers(tmp_path: Path) -> None:
    csv_file = tmp_path / "results.csv"
    header = (
        "                  epoch,         train/box_loss,         train/cls_loss,"
        "         train/dfl_loss,       metrics/mAP50(B),    metrics/mAP50-95(B),"
        "   metrics/precision(B),      metrics/recall(B),                 lr/pg0\n"
    )
    row = (
        "                      1,                  1.250,                  1.800,"
        "                  1.100,                  0.412,                  0.215,"
        "                  0.520,                  0.410,                  0.0005\n"
    )
    csv_file.write_text(header + row, encoding="utf-8")
    rows = parse_ultralytics_results_csv(csv_file)
    assert len(rows) == 1
    assert rows[0]["epoch"] == 1
    assert rows[0]["val_map_50"] == 0.412
    assert abs(rows[0]["train_loss"] - 4.15) < 1e-4
