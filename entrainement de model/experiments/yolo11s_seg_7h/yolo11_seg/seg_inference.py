"""Pure CPU ONNX Runtime dual-output decoder for YOLO11-seg (boxes + 32-coeff pixel masks)."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image

from yolo11_seg.seg_dataset import ensure_parent_workspace_on_path


def _sigmoid_stable(x: np.ndarray) -> np.ndarray:
    z = np.clip(np.asarray(x, dtype=np.float32), -60.0, 60.0)
    return 1.0 / (1.0 + np.exp(-z))


def decode_yolo_seg_onnx_outputs(
    output0: np.ndarray,
    output1: np.ndarray,
    *,
    num_classes: int,
    num_mask_coeffs: int = 32,
    score_threshold: float = 0.25,
    iou_threshold: float = 0.45,
    max_detections: int = 50,
    yolo_to_vc_id: dict[int, int],
    input_size: int = 640,
    mask_eval_size: int | None = None,
    compute_masks: bool = True,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Decode ONNX output0 (1,4+nc+32,8400) + output1 (1,32,Hp,Wp) on CPU without PyTorch."""
    ensure_parent_workspace_on_path()
    from src.preprocessing import nms_boxes_numpy  # noqa: PLC0415

    target_mask_sz = int(mask_eval_size if mask_eval_size is not None else input_size)
    det = np.asarray(output0, dtype=np.float32)
    proto = np.asarray(output1, dtype=np.float32)
    if det.ndim == 3 and det.shape[0] == 1:
        det = det[0]
    if proto.ndim == 4 and proto.shape[0] == 1:
        proto = proto[0]

    expected_cols = 4 + num_classes + num_mask_coeffs
    if det.ndim == 2 and det.shape[0] == expected_cols and det.shape[1] > expected_cols:
        det = det.T

    if det.size == 0:
        return (
            np.zeros((0, 4), dtype=np.float32),
            np.zeros((0,), dtype=np.int64),
            np.zeros((0,), dtype=np.float32),
            np.zeros((0, target_mask_sz, target_mask_sz), dtype=bool),
        )

    if det.ndim != 2 or det.shape[1] < expected_cols:
        raise ValueError(
            f"Unexpected YOLO-seg output0 shape {det.shape}; expected (*, {expected_cols})."
        )
    if proto.ndim != 3 or proto.shape[0] != num_mask_coeffs:
        raise ValueError(
            f"Unexpected YOLO-seg output1 shape {proto.shape}; "
            f"expected ({num_mask_coeffs}, H, W)."
        )

    cls_scores = det[:, 4 : 4 + num_classes]
    best_yolo_cls = np.argmax(cls_scores, axis=1)
    best_scores = np.max(cls_scores, axis=1)

    keep_score = best_scores >= float(score_threshold)
    if not np.any(keep_score):
        return (
            np.zeros((0, 4), dtype=np.float32),
            np.zeros((0,), dtype=np.int64),
            np.zeros((0,), dtype=np.float32),
            np.zeros((0, target_mask_sz, target_mask_sz), dtype=bool),
        )

    det_cand = det[keep_score]
    sc_cand = best_scores[keep_score]
    cls_cand = best_yolo_cls[keep_score]

    cx, cy, bw, bh = det_cand[:, 0], det_cand[:, 1], det_cand[:, 2], det_cand[:, 3]
    xyxy = np.stack([cx - 0.5 * bw, cy - 0.5 * bh, cx + 0.5 * bw, cy + 0.5 * bh], axis=1).astype(
        np.float32
    )

    keep_idx = nms_boxes_numpy(
        xyxy,
        sc_cand,
        iou_threshold=iou_threshold,
        class_ids=cls_cand,
        class_agnostic=False,
    )
    if len(keep_idx) > int(max_detections):
        keep_idx = keep_idx[: int(max_detections)]

    final_boxes = xyxy[keep_idx]
    final_scores = sc_cand[keep_idx].astype(np.float32)
    final_yolo_cls = cls_cand[keep_idx]
    final_vc_labels = np.asarray(
        [yolo_to_vc_id.get(int(c), int(c) + 1) for c in final_yolo_cls],
        dtype=np.int64,
    )
    coeffs = det_cand[keep_idx, 4 + num_classes : 4 + num_classes + num_mask_coeffs]
    if not compute_masks:
        return (
            final_boxes,
            final_vc_labels,
            final_scores,
            np.zeros((0, target_mask_sz, target_mask_sz), dtype=bool),
        )

    # Prototype reconstruction: (N, 32) @ (32, Hp * Wp) -> (N, Hp, Wp)
    _, ph, pw = proto.shape
    raw_masks = _sigmoid_stable(coeffs @ proto.reshape(num_mask_coeffs, -1)).reshape(-1, ph, pw)

    # Process each mask: upsample cleanly & crop outside predicted box
    masks_out = np.zeros((len(final_boxes), target_mask_sz, target_mask_sz), dtype=bool)
    scale_to_eval = float(target_mask_sz) / float(input_size)

    for idx, (m_low, box) in enumerate(zip(raw_masks, final_boxes, strict=True)):
        if (ph, pw) != (target_mask_sz, target_mask_sz):
            m_up = cv2.resize(
                m_low,
                (target_mask_sz, target_mask_sz),
                interpolation=cv2.INTER_LINEAR,
            )
        else:
            m_up = m_low
        x1 = max(0, min(target_mask_sz, int(np.floor(float(box[0]) * scale_to_eval))))
        y1 = max(0, min(target_mask_sz, int(np.floor(float(box[1]) * scale_to_eval))))
        x2 = max(0, min(target_mask_sz, int(np.ceil(float(box[2]) * scale_to_eval))))
        y2 = max(0, min(target_mask_sz, int(np.ceil(float(box[3]) * scale_to_eval))))
        if x2 <= x1 or y2 <= y1:
            continue
        cropped = np.zeros((target_mask_sz, target_mask_sz), dtype=bool)
        cropped[y1:y2, x1:x2] = m_up[y1:y2, x1:x2] >= 0.50
        masks_out[idx] = cropped

    return final_boxes, final_vc_labels, final_scores, masks_out


def unproject_letterbox_mask(mask_lb: np.ndarray, meta: dict[str, float]) -> np.ndarray:
    """Remove letterbox padding from a binary mask and resize back to original WxH."""
    orig_w = max(1, int(round(meta["orig_w"])))
    orig_h = max(1, int(round(meta["orig_h"])))
    mh, mw = mask_lb.shape[:2]
    scale_lb = float(mw) / max(1.0, float(meta["target_size"]))

    px = int(round(meta["pad_x"] * scale_lb))
    py = int(round(meta["pad_y"] * scale_lb))
    new_w = max(1, int(round(orig_w * meta["scale"] * scale_lb)))
    new_h = max(1, int(round(orig_h * meta["scale"] * scale_lb)))

    x2 = min(mw, px + new_w)
    y2 = min(mh, py + new_h)
    valid_crop = mask_lb[py:y2, px:x2].astype(np.uint8)
    if valid_crop.size == 0:
        return np.zeros((orig_h, orig_w), dtype=bool)
    resized = cv2.resize(valid_crop, (orig_w, orig_h), interpolation=cv2.INTER_NEAREST)
    return resized > 0


class YoloSegOnnxPredictor:
    """Standalone ONNX Runtime CPU predictor for YOLO11-seg vehicle damage masks & boxes."""

    def __init__(
        self,
        exported_dir: Path,
        *,
        score_threshold: float | None = None,
        nms_iou_threshold: float | None = None,
    ) -> None:
        ensure_parent_workspace_on_path()
        from src.utils import (  # noqa: PLC0415
            get_id_to_class_name,
            get_yolo_to_vericlaim_id,
            load_class_mapping,
        )

        self.exported_dir = Path(exported_dir)
        pre_path = self.exported_dir / "preprocessing_config.json"
        map_path = self.exported_dir / "class_mapping.json"
        onnx_path = self.exported_dir / "model.onnx"
        if not onnx_path.exists():
            raise FileNotFoundError(f"Segmentation ONNX model missing: '{onnx_path}'")

        self.pre_cfg = json.loads(pre_path.read_text(encoding="utf-8"))
        self.mapping = (
            json.loads(map_path.read_text(encoding="utf-8"))
            if map_path.exists()
            else load_class_mapping()
        )
        self.id_to_name = get_id_to_class_name(self.mapping)
        self.num_classes = len(self.mapping.get("classes", []))
        self.num_mask_coeffs = int(self.pre_cfg.get("num_mask_coeffs", 32))
        self.image_size = int(self.pre_cfg.get("image_size", 640))
        self.score_threshold = float(
            score_threshold
            if score_threshold is not None
            else self.pre_cfg.get("score_threshold", 0.25)
        )
        self.nms_iou_threshold = float(
            nms_iou_threshold
            if nms_iou_threshold is not None
            else self.pre_cfg.get("nms_iou_threshold", 0.45)
        )
        self.max_detections = int(self.pre_cfg.get("max_detections_per_image", 50))
        raw_y2vc = self.pre_cfg.get("yolo_to_vericlaim_id")
        self.yolo_to_vc_id = (
            {int(k): int(v) for k, v in raw_y2vc.items()}
            if isinstance(raw_y2vc, dict)
            else get_yolo_to_vericlaim_id(self.mapping)
        )

        import onnxruntime as ort  # noqa: PLC0415

        self.session = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
        self.input_name = self.session.get_inputs()[0].name

    def predict_raw(
        self,
        image_path: Path | str,
        *,
        min_score: float | None = None,
        mask_eval_size: int | None = None,
        compute_masks: bool = True,
    ) -> dict[str, Any]:
        """Run CPU ONNX forward pass returning boxes + binary segmentation masks."""
        ensure_parent_workspace_on_path()
        from src.preprocessing import preprocess_for_inference, unproject_boxes  # noqa: PLC0415

        thresh = float(min_score if min_score is not None else self.score_threshold)
        with Image.open(image_path) as img:
            img.load()
            rgb = img.convert("RGB")
            orig_w, orig_h = rgb.size
            batch_np, meta, _ = preprocess_for_inference(rgb, self.pre_cfg)

        t0 = time.perf_counter()
        outputs = self.session.run(None, {self.input_name: batch_np.astype(np.float32)})
        boxes_lb, labels_arr, scores_arr, masks_eval = decode_yolo_seg_onnx_outputs(
            outputs[0],
            outputs[1],
            num_classes=self.num_classes,
            num_mask_coeffs=self.num_mask_coeffs,
            score_threshold=thresh,
            iou_threshold=self.nms_iou_threshold,
            max_detections=self.max_detections,
            yolo_to_vc_id=self.yolo_to_vc_id,
            input_size=self.image_size,
            mask_eval_size=mask_eval_size,
            compute_masks=compute_masks,
        )
        latency_ms = (time.perf_counter() - t0) * 1000.0
        boxes_orig = unproject_boxes(boxes_lb, meta)

        return {
            "boxes_letterbox": boxes_lb,
            "boxes_orig": boxes_orig,
            "masks_eval": masks_eval,
            "labels": labels_arr,
            "scores": scores_arr,
            "meta": meta,
            "orig_size": (orig_w, orig_h),
            "latency_ms": latency_ms,
        }
