"""Self-contained CPU inference engine (ONNX Runtime / PyTorch) + VeriClaim adapter."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from src.preprocessing import nms_boxes_numpy, preprocess_for_inference, unproject_boxes
from src.utils import (
    get_id_to_class_name,
    get_yolo_to_vericlaim_id,
    load_class_mapping,
    load_config,
)


def derive_vericlaim_severity(
    detections: list[dict[str, Any]],
    *,
    image_width: int,
    image_height: int,
    mapping: dict[str, Any],
) -> str:
    """Map predicted damage bounding boxes & classes deterministically to VeriClaim severity."""
    if not detections:
        return "none"

    rules = mapping.get("vericlaim_severity_rules", {})
    minor_max = float(rules.get("minor_max_area_ratio", 0.03))
    mod_max = float(rules.get("moderate_max_area_ratio", 0.12))
    high_classes = {str(c).lower() for c in rules.get("high_severity_classes", [])}

    img_area = max(1.0, float(image_width * image_height))
    total_box_area = 0.0
    has_high_class = False

    for det in detections:
        box = det.get("bbox_xyxy", [0.0, 0.0, 0.0, 0.0])
        bw = max(0.0, float(box[2]) - float(box[0]))
        bh = max(0.0, float(box[3]) - float(box[1]))
        total_box_area += bw * bh
        if str(det.get("damage_type", "")).lower() in high_classes:
            has_high_class = True

    area_ratio = total_box_area / img_area
    if area_ratio >= mod_max or (has_high_class and area_ratio >= minor_max):
        return "severe"
    if area_ratio >= minor_max or has_high_class or len(detections) >= 3:
        return "moderate"
    return "minor"


def detections_to_vericlaim_payload(
    detections: list[dict[str, Any]],
    *,
    image_width: int,
    image_height: int,
    mapping: dict[str, Any],
) -> dict[str, Any]:
    """Convert raw bounding-box detections into VeriClaim VisionDamageExtraction format."""
    if not detections:
        return {
            "damage_detected": False,
            "severity": "none",
            "zone": "undetermined",
            "confidence": 0.90,
            "summary": "Aucun dommage visible detecte par le modele entraine sur VehiDE.",
            "class_counts": {},
            "detections": [],
        }

    severity = derive_vericlaim_severity(
        detections,
        image_width=image_width,
        image_height=image_height,
        mapping=mapping,
    )
    top_conf = max(float(d.get("confidence", 0.5)) for d in detections)
    class_counts: dict[str, int] = {}
    for det in detections:
        cname = str(det["damage_type"])
        class_counts[cname] = class_counts.get(cname, 0) + 1

    class_summary = ", ".join(f"{cnt}x {cls}" for cls, cnt in sorted(class_counts.items()))
    summary = (
        f"Dommage detecte ({severity}) par modele VehiDE ({len(detections)} zone(s) : "
        f"{class_summary})."
    )
    return {
        "damage_detected": True,
        "severity": severity,
        "zone": "undetermined",
        "confidence": round(min(1.0, max(0.0, top_conf)), 4),
        "summary": summary,
        "class_counts": class_counts,
        "detections": detections,
    }


def decode_yolo_onnx_output(
    raw_output: np.ndarray,
    *,
    num_classes: int,
    score_threshold: float,
    iou_threshold: float,
    max_detections: int,
    yolo_to_vc_id: dict[int, int],
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Decode Ultralytics YOLO11 raw ONNX tensor (1, 4+nc, N) into letterbox XYXY/labels/scores."""
    arr = np.asarray(raw_output, dtype=np.float32)
    if arr.ndim == 3 and arr.shape[0] == 1:
        arr = arr[0]
    if arr.size == 0:
        return (
            np.zeros((0, 4), dtype=np.float32),
            np.zeros((0,), dtype=np.int64),
            np.zeros((0,), dtype=np.float32),
        )

    # Standard nms=False layout is (4 + nc, num_anchors) -> transpose to (num_anchors, 4 + nc)
    if arr.ndim == 2 and arr.shape[0] == (4 + num_classes) and arr.shape[1] > (4 + num_classes):
        arr = arr.T

    # Handle optional nms=True export layout (M, 6) = [x1, y1, x2, y2, score, cls]
    if arr.ndim == 2 and arr.shape[1] == 6:
        scores = arr[:, 4]
        keep = scores >= float(score_threshold)
        boxes_xyxy = arr[keep, :4].astype(np.float32)
        scores_kept = scores[keep].astype(np.float32)
        raw_cls = arr[keep, 5].astype(np.int64)
        vc_labels = np.asarray(
            [yolo_to_vc_id.get(int(c), int(c) + 1) for c in raw_cls],
            dtype=np.int64,
        )
        return boxes_xyxy[:max_detections], vc_labels[:max_detections], scores_kept[:max_detections]

    if arr.ndim != 2 or arr.shape[1] < 4 + num_classes:
        raise ValueError(
            f"Unexpected YOLO ONNX output shape {arr.shape}; expected (*, {4 + num_classes})."
        )

    cls_scores = arr[:, 4 : 4 + num_classes]
    best_yolo_cls = np.argmax(cls_scores, axis=1)
    best_scores = np.max(cls_scores, axis=1)

    mask = best_scores >= float(score_threshold)
    if not np.any(mask):
        return (
            np.zeros((0, 4), dtype=np.float32),
            np.zeros((0,), dtype=np.int64),
            np.zeros((0,), dtype=np.float32),
        )

    cand_boxes = arr[mask, :4]
    cand_scores = best_scores[mask]
    cand_cls = best_yolo_cls[mask]

    cx = cand_boxes[:, 0]
    cy = cand_boxes[:, 1]
    bw = cand_boxes[:, 2]
    bh = cand_boxes[:, 3]
    xyxy = np.stack([cx - 0.5 * bw, cy - 0.5 * bh, cx + 0.5 * bw, cy + 0.5 * bh], axis=1).astype(
        np.float32
    )

    keep_idx = nms_boxes_numpy(
        xyxy,
        cand_scores,
        iou_threshold=iou_threshold,
        class_ids=cand_cls,
        class_agnostic=False,
    )
    if len(keep_idx) > int(max_detections):
        keep_idx = keep_idx[: int(max_detections)]

    final_boxes = xyxy[keep_idx]
    final_scores = cand_scores[keep_idx].astype(np.float32)
    final_raw_cls = cand_cls[keep_idx]
    final_vc_labels = np.asarray(
        [yolo_to_vc_id.get(int(c), int(c) + 1) for c in final_raw_cls],
        dtype=np.int64,
    )
    return final_boxes, final_vc_labels, final_scores


class VeriClaimDamagePredictor:
    """Standalone CPU predictor loading ONNX (YOLO11/TorchVision) or PyTorch weights."""

    def __init__(
        self,
        exported_dir: Path,
        *,
        score_threshold: float | None = None,
        nms_iou_threshold: float | None = None,
    ) -> None:
        self.exported_dir = Path(exported_dir)
        pre_path = self.exported_dir / "preprocessing_config.json"
        map_path = self.exported_dir / "class_mapping.json"

        self.pre_cfg: dict[str, Any] = (
            json.loads(pre_path.read_text(encoding="utf-8"))
            if pre_path.exists()
            else load_config().get("preprocessing", {})
        )
        self.mapping: dict[str, Any] = (
            json.loads(map_path.read_text(encoding="utf-8"))
            if map_path.exists()
            else load_class_mapping()
        )
        self.id_to_name = get_id_to_class_name(self.mapping)
        self.num_classes = len(self.mapping.get("classes", []))
        self.model_family = str(self.pre_cfg.get("model_family", "yolo11")).lower()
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
        if isinstance(raw_y2vc, dict):
            self.yolo_to_vc_id = {int(k): int(v) for k, v in raw_y2vc.items()}
        else:
            self.yolo_to_vc_id = get_yolo_to_vericlaim_id(self.mapping)

        self._backend = "none"
        self._onnx_session: Any = None
        self._torch_model: Any = None

        onnx_path = self.exported_dir / "model.onnx"
        pt_weights_path = self.exported_dir / "model_weights.pt"

        if onnx_path.exists():
            try:
                import onnxruntime as ort  # noqa: PLC0415

                self._onnx_session = ort.InferenceSession(
                    str(onnx_path),
                    providers=["CPUExecutionProvider"],
                )
                self._backend = "onnxruntime"
            except Exception:
                self._onnx_session = None

        if (
            self._onnx_session is None
            and pt_weights_path.exists()
            and self.model_family != "yolo11"
        ):
            import torch  # noqa: PLC0415

            from src.model import build_detection_model  # noqa: PLC0415

            cfg_stub = {
                "model": {
                    "torchvision_fallback_architecture": self.pre_cfg.get(
                        "architecture", "ssdlite320_mobilenet_v3_large"
                    ),
                    "pretrained_weights": False,
                    "eval_raw_score_threshold": 0.01,
                    "nms_iou_threshold": self.nms_iou_threshold,
                },
                "preprocessing": self.pre_cfg,
            }
            model = build_detection_model(cfg_stub, self.mapping)
            state = torch.load(
                str(pt_weights_path), map_location=torch.device("cpu"), weights_only=True
            )
            model.load_state_dict(state)
            model.eval()
            self._torch_model = model
            self._backend = "pytorch_cpu"

        if self._backend == "none":
            raise FileNotFoundError(
                f"No runnable exported model found inside '{self.exported_dir}' "
                "(expected model.onnx with onnxruntime)."
            )

    @property
    def backend(self) -> str:
        return self._backend

    def predict_raw(
        self,
        image_path: Path | str,
        *,
        min_score: float | None = None,
    ) -> dict[str, Any]:
        """Run CPU forward pass returning both letterbox & original-resolution boxes + latency."""
        path = Path(image_path)
        thresh = float(min_score if min_score is not None else self.score_threshold)

        with Image.open(path) as img:
            img.load()
            rgb = img.convert("RGB")
            orig_w, orig_h = rgb.size
            batch_np, meta, _ = preprocess_for_inference(rgb, self.pre_cfg)

        t0 = time.perf_counter()
        if self._backend == "onnxruntime":
            input_name = self._onnx_session.get_inputs()[0].name
            outputs = self._onnx_session.run(
                None, {input_name: batch_np.astype(np.float32)}
            )
            if len(outputs) == 1 or self.model_family == "yolo11":
                boxes_lb, labels_arr, scores_arr = decode_yolo_onnx_output(
                    outputs[0],
                    num_classes=self.num_classes,
                    score_threshold=thresh,
                    iou_threshold=self.nms_iou_threshold,
                    max_detections=self.max_detections,
                    yolo_to_vc_id=self.yolo_to_vc_id,
                )
            else:
                boxes_lb = np.asarray(outputs[0], dtype=np.float32)
                labels_arr = np.asarray(outputs[1], dtype=np.int64)
                scores_arr = np.asarray(outputs[2], dtype=np.float32)
                mask = (scores_arr >= thresh) & (labels_arr > 0)
                boxes_lb = boxes_lb[mask]
                labels_arr = labels_arr[mask]
                scores_arr = scores_arr[mask]
        else:
            import torch  # noqa: PLC0415

            with torch.no_grad():
                tensor_in = torch.from_numpy(batch_np[0])
                out = self._torch_model([tensor_in])[0]
                boxes_lb = out["boxes"].detach().cpu().numpy().astype(np.float32)
                labels_arr = out["labels"].detach().cpu().numpy().astype(np.int64)
                scores_arr = out["scores"].detach().cpu().numpy().astype(np.float32)
                mask = (scores_arr >= thresh) & (labels_arr > 0)
                boxes_lb = boxes_lb[mask]
                labels_arr = labels_arr[mask]
                scores_arr = scores_arr[mask]

        latency_ms = (time.perf_counter() - t0) * 1000.0
        orig_boxes = unproject_boxes(boxes_lb, meta)
        return {
            "boxes_letterbox": boxes_lb,
            "boxes_orig": orig_boxes,
            "labels": labels_arr,
            "scores": scores_arr,
            "meta": meta,
            "orig_size": (orig_w, orig_h),
            "latency_ms": latency_ms,
        }

    def predict_image(
        self,
        image_path: Path | str,
        *,
        score_threshold: float | None = None,
    ) -> dict[str, Any]:
        """Run CPU object detection on one image path and return VeriClaim payload."""
        path = Path(image_path)
        thresh = float(score_threshold if score_threshold is not None else self.score_threshold)
        raw = self.predict_raw(path, min_score=thresh)
        orig_w, orig_h = raw["orig_size"]

        detections: list[dict[str, Any]] = []
        for box, lbl, sc in zip(
            raw["boxes_orig"], raw["labels"], raw["scores"], strict=True
        ):
            cid = int(lbl)
            if cid == 0 or float(sc) < thresh:
                continue
            detections.append(
                {
                    "class_id": cid,
                    "damage_type": self.id_to_name.get(cid, str(cid)),
                    "confidence": round(float(sc), 4),
                    "bbox_xyxy": [round(float(x), 1) for x in box.tolist()],
                }
            )

        payload = detections_to_vericlaim_payload(
            detections,
            image_width=orig_w,
            image_height=orig_h,
            mapping=self.mapping,
        )
        payload["backend"] = self._backend
        payload["model_family"] = self.model_family
        payload["architecture"] = str(self.pre_cfg.get("architecture", "yolo11s"))
        payload["latency_ms"] = round(float(raw["latency_ms"]), 2)
        payload["source_image"] = path.name
        return payload
