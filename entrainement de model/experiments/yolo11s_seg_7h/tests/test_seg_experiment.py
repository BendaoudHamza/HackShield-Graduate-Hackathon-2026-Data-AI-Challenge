"""Unit tests for isolated 7-hour YOLO11s-seg experiment (zero GPU/training required)."""

from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

import nbformat
import numpy as np
from PIL import Image

EXP_DIR = Path(__file__).resolve().parents[1]
if str(EXP_DIR) not in sys.path:
    sys.path.insert(0, str(EXP_DIR))

from yolo11_seg.budget import CumulativeBudgetTracker, compute_7h_epoch_budget  # noqa: E402
from yolo11_seg.seg_dataset import (  # noqa: E402
    ensure_parent_workspace_on_path,
    export_yolo_seg_dataset,
    load_experiment_config,
)
from yolo11_seg.seg_evaluate import (  # noqa: E402
    compute_coco_ap_for_mode,
    compute_mask_iou_matrix,
    rasterize_polygons_letterbox,
)
from yolo11_seg.seg_inference import decode_yolo_seg_onnx_outputs  # noqa: E402
from yolo11_seg.seg_train import parse_seg_results_csv  # noqa: E402


def test_budget_calculator_and_cumulative_tracker(tmp_path: Path) -> None:
    plan = compute_7h_epoch_budget(
        360.0,  # 6.0 min/epoch -> net 395 min / 6.0 min = 65 epochs
        target_gpu_hours=7.0,
        overhead_reserve_minutes=25.0,
        close_mosaic_ratio=0.20,
        min_epochs=45,
        max_epochs=100,
    )
    assert plan["calculated_epochs"] == 65
    assert plan["close_mosaic_epochs"] == 13
    assert plan["projected_net_training_hours"] == 6.5

    state_file = tmp_path / "budget_state.json"
    tracker = CumulativeBudgetTracker(state_file, target_gpu_hours=7.0)
    tracker.start_run(planned_epochs=65, resume=False)
    tracker.record_epoch(epoch=1, epoch_seconds=360.0, val_box_map50=0.10, val_mask_map50=0.09)
    tracker.record_epoch(epoch=1, epoch_seconds=360.0, val_box_map50=0.10, val_mask_map50=0.09)
    assert tracker.state["epochs_completed"] == 1
    assert tracker.state["cumulative_gpu_seconds"] == 360.0

    tracker_resumed = CumulativeBudgetTracker(state_file, target_gpu_hours=7.0)
    tracker_resumed.start_run(planned_epochs=65, resume=True)
    tracker_resumed.record_epoch(
        epoch=2, epoch_seconds=355.0, val_box_map50=0.14, val_mask_map50=0.12
    )
    assert tracker_resumed.state["epochs_completed"] == 2
    assert tracker_resumed.state["cumulative_gpu_seconds"] == 715.0


def test_export_yolo_seg_dataset_preserves_polygons(tmp_path: Path) -> None:
    ensure_parent_workspace_on_path()
    from src.dataset import ImageRecord, RegionAnnotation  # noqa: PLC0415
    from src.utils import load_class_mapping  # noqa: PLC0415

    mapping = load_class_mapping(EXP_DIR.parents[1] / "configs" / "class_mapping.json")
    img_path = tmp_path / "sample.jpg"
    Image.new("RGB", (800, 600), color=(140, 140, 140)).save(img_path)

    rec = ImageRecord(
        image_id="train:sample.jpg",
        filename="sample.jpg",
        image_path=img_path,
        width=800,
        height=600,
        regions=[
            RegionAnnotation(
                raw_label="tray_son",
                canonical_label="scratch",
                class_id=1,
                bbox_xyxy=[80.0, 60.0, 240.0, 180.0],
                polygon_points=[(80.0, 60.0), (240.0, 80.0), (220.0, 180.0), (90.0, 150.0)],
            )
        ],
    )
    data_yaml, stats = export_yolo_seg_dataset(
        {"train": [rec], "val": [rec]}, mapping, tmp_path / "yolo_seg"
    )
    assert data_yaml.exists()
    assert stats["train"]["polygons"] == 1
    assert stats["train"]["rect_fallbacks"] == 0

    lbl_path = tmp_path / "yolo_seg" / "labels" / "train" / "sample.txt"
    lbl_line = lbl_path.read_text(encoding="utf-8").strip()
    parts = lbl_line.split()
    assert parts[0] == "0"
    assert len(parts) == 9  # 1 class id + 4 polygon vertices (8 floats)
    assert abs(float(parts[1]) - 0.1) < 1e-4


def test_decode_yolo_seg_onnx_and_mask_coco_ap() -> None:
    ensure_parent_workspace_on_path()
    from src.dataset import RegionAnnotation  # noqa: PLC0415
    from src.utils import (  # noqa: PLC0415
        get_id_to_class_name,
        get_yolo_to_vericlaim_id,
        load_class_mapping,
    )

    mapping = load_class_mapping(EXP_DIR.parents[1] / "configs" / "class_mapping.json")
    y2vc = get_yolo_to_vericlaim_id(mapping)
    id_map = get_id_to_class_name(mapping)
    nc = len(y2vc)

    # Synthetic dual ONNX outputs matching YOLO11s-seg shapes
    output0 = np.zeros((1, 4 + nc + 32, 8400), dtype=np.float32)
    output1 = np.zeros((1, 32, 160, 160), dtype=np.float32)

    # Active prototype mask inside center [40:120, 40:120] -> corresponds to [160:480] in 640px
    output1[0, 0, 40:120, 40:120] = 6.0  # sigmoid(+6) > 0.5
    output1[0, 0, :40, :] = -6.0
    output1[0, 0, 120:, :] = -6.0

    # Anchor 5: broken_glass (yolo_idx=2 -> vc_id=3), center (320, 320), size (320, 320)
    output0[0, 0:4, 5] = [320.0, 320.0, 320.0, 320.0]
    output0[0, 4 + 2, 5] = 0.92
    output0[0, 4 + nc, 5] = 1.0  # weight 1.0 on prototype 0

    boxes, labels, scores, masks = decode_yolo_seg_onnx_outputs(
        output0,
        output1,
        num_classes=nc,
        score_threshold=0.25,
        iou_threshold=0.45,
        max_detections=50,
        yolo_to_vc_id=y2vc,
        input_size=640,
        mask_eval_size=160,
    )
    assert len(boxes) == 1
    assert labels.tolist() == [3]
    assert float(scores[0]) > 0.90
    assert masks.shape == (1, 160, 160)
    assert int(masks[0].sum()) == 80 * 80

    # Verify GT polygon rasterization & Mask COCO AP@0.5 / AP@0.5:0.95
    meta = {
        "orig_w": 640.0,
        "orig_h": 640.0,
        "target_size": 640.0,
        "scale": 1.0,
        "pad_x": 0.0,
        "pad_y": 0.0,
    }
    reg = RegionAnnotation(
        raw_label="vo_kinh",
        canonical_label="broken_glass",
        class_id=3,
        bbox_xyxy=[160.0, 160.0, 480.0, 480.0],
        polygon_points=[(160.0, 160.0), (480.0, 160.0), (480.0, 480.0), (160.0, 480.0)],
    )
    gt_masks, gt_boxes, gt_labels = rasterize_polygons_letterbox([reg], meta, mask_size=160)
    ious = compute_mask_iou_matrix(masks, gt_masks)
    assert float(ious[0, 0]) > 0.95

    coco_mask = compute_coco_ap_for_mode(
        [{"boxes": boxes, "masks": masks, "labels": labels, "scores": scores}],
        [{"boxes": gt_boxes, "masks": gt_masks, "labels": gt_labels}],
        class_ids=[3],
        id_to_name=id_map,
        iou_thresholds=[0.50, 0.55, 0.60, 0.65, 0.70, 0.75, 0.80, 0.85, 0.90, 0.95],
        mode="mask",
        score_threshold=0.25,
    )
    assert coco_mask["map_50"] == 1.0
    assert coco_mask["map_50_95"] == 1.0


def test_experiment_config_and_notebook_guards(tmp_path: Path) -> None:
    cfg = load_experiment_config(EXP_DIR / "config.yaml")
    assert cfg["model"]["architecture"] == "yolo11s-seg"
    assert cfg["model"]["pretrained_weights"] == "yolo11s-seg.pt"
    assert cfg["training"]["erasing"] == 0.0
    assert cfg["training"]["early_stopping_patience"] == 0
    assert cfg["budget"]["target_gpu_hours"] == 7.0

    nb = nbformat.read(str(EXP_DIR / "Nexora_YOLO11s_Seg_7h.ipynb"), as_version=4)
    nbformat.validate(nb)
    code_src = "\n".join(c.source for c in nb.cells if c.cell_type == "code")
    for c in nb.cells:
        if c.cell_type == "code":
            ast.parse(c.source)
    assert "RUN_PILOT_PROBE = False" in code_src
    assert "RUN_FULL_TRAINING = False" in code_src
    assert "RESUME_FROM_DRIVE = False" in code_src

    csv_file = tmp_path / "results.csv"
    csv_file.write_text(
        "epoch,time,train/box_loss,train/seg_loss,train/cls_loss,train/dfl_loss,"
        "metrics/mAP50(B),metrics/mAP50-95(B),metrics/mAP50(M),metrics/mAP50-95(M),"
        "metrics/precision(M),metrics/recall(M),lr/pg0\n"
        "1,340.5,1.8,2.1,2.9,1.9,0.08,0.04,0.07,0.03,0.22,0.18,0.001\n",
        encoding="utf-8",
    )
    rows = parse_seg_results_csv(csv_file)
    assert len(rows) == 1
    assert rows[0]["val_mask_map50"] == 0.07
    _ = json.dumps(rows)
