"""Self-contained ONNX Runtime CPU predictor for YOLO11s-seg (with YOLO11s Det fallback)."""

from __future__ import annotations

import io
import json
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import onnxruntime as ort
from PIL import Image

from vericlaim.vision.hashing import compute_sha256_file
from vericlaim.vision.preprocessing import (
    LetterboxMeta,
    compute_unpadded_mask_union,
    nms_boxes_numpy,
    preprocess_image,
    unproject_boxes,
)
from vericlaim.vision.thresholds import (
    VisionDetection,
    VisionThresholdConfig,
    classify_support_and_severity,
    load_vision_thresholds,
)


class VisionModelIntegrityError(RuntimeError):
    """Raised when ONNX model files are missing or fail SHA-256 verification."""


@dataclass(slots=True)
class VisionPrediction:
    """Complete structured vision inference result ready for ImageDamageSpecialist."""

    backend: str
    model_architecture: str
    model_sha256: str
    orig_size: tuple[int, int]
    latency_ms: float
    damage_detected: bool
    support_tier: str
    severity: str
    requires_vision_confirmation: bool
    top_confidence: float
    total_mask_area_px: int
    total_damage_area_pct: float
    damage_classes: list[str]
    detections: list[VisionDetection] = field(default_factory=list)


def _sigmoid_stable(x: np.ndarray) -> np.ndarray:
    z = np.clip(np.asarray(x, dtype=np.float32), -60.0, 60.0)
    return 1.0 / (1.0 + np.exp(-z))


def _resolve_id_mappings(
    pre_cfg: dict[str, Any],
    mapping: dict[str, Any],
) -> tuple[dict[int, int], dict[int, str], int]:
    """Build (yolo_id -> vc_id, vc_id -> name, num_classes) consistently."""
    classes = mapping.get("classes", [])
    num_classes = len(classes) if classes else 7
    id_to_name: dict[int, str] = {}
    yolo_to_vc: dict[int, int] = {}

    for entry in classes:
        vc_id = int(entry["id"])
        y_id = int(entry["yolo_id"])
        id_to_name[vc_id] = str(entry["name"])
        yolo_to_vc[y_id] = vc_id

    raw_y2vc = pre_cfg.get("yolo_to_vericlaim_id")
    if isinstance(raw_y2vc, dict):
        yolo_to_vc = {int(k): int(v) for k, v in raw_y2vc.items()}
    raw_i2c = pre_cfg.get("id_to_class")
    if isinstance(raw_i2c, dict):
        for k, v in raw_i2c.items():
            if int(k) != 0:
                id_to_name[int(k)] = str(v)

    return yolo_to_vc, id_to_name, num_classes


class YoloOnnxDamagePredictor:
    """Thread-safe CPU ONNX Runtime predictor supporting YOLO11s-seg and YOLO11s Det."""

    def __init__(
        self,
        model_dir: Path,
        *,
        thresholds_path: Path | None = None,
        verify_sha256: bool = True,
        intra_op_threads: int | None = None,
    ) -> None:
        self.model_dir = Path(model_dir)
        manifest_path = self.model_dir / "model_manifest.json"
        pre_path = self.model_dir / "preprocessing_config.json"
        map_path = self.model_dir / "class_mapping.json"
        onnx_path = self.model_dir / "model.onnx"

        if not onnx_path.exists():
            raise VisionModelIntegrityError(f"ONNX model missing: '{onnx_path}'")
        if not pre_path.exists():
            raise VisionModelIntegrityError(f"Preprocessing config missing: '{pre_path}'")

        self.manifest = (
            json.loads(manifest_path.read_text(encoding="utf-8"))
            if manifest_path.exists()
            else {}
        )
        self.pre_cfg = json.loads(pre_path.read_text(encoding="utf-8"))
        self.mapping = (
            json.loads(map_path.read_text(encoding="utf-8")) if map_path.exists() else {}
        )
        self.model_sha256 = compute_sha256_file(onnx_path)

        expected_sha = (self.manifest.get("artifacts") or {}).get("onnx_sha256")
        if verify_sha256 and expected_sha and self.model_sha256 != str(expected_sha):
            raise VisionModelIntegrityError(
                f"ONNX SHA-256 mismatch for '{onnx_path}': "
                f"expected {expected_sha}, got {self.model_sha256}."
            )

        self.thresholds: VisionThresholdConfig = load_vision_thresholds(
            thresholds_path or (self.model_dir / "vision_thresholds.json"),
            class_mapping_path=map_path,
            pre_cfg=self.pre_cfg,
        )
        self.yolo_to_vc, self.id_to_name, self.num_classes = _resolve_id_mappings(
            self.pre_cfg, self.mapping
        )
        self.image_size = int(self.pre_cfg.get("image_size", 640))
        self.num_mask_coeffs = int(self.pre_cfg.get("num_mask_coeffs", 32))
        self.architecture = str(
            self.pre_cfg.get("architecture")
            or self.manifest.get("architecture")
            or "yolo11s-seg"
        )

        sess_opts = ort.SessionOptions()
        sess_opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        sess_opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        sess_opts.inter_op_num_threads = 1
        if intra_op_threads is not None:
            sess_opts.intra_op_num_threads = int(intra_op_threads)

        self.session = ort.InferenceSession(
            str(onnx_path),
            sess_options=sess_opts,
            providers=["CPUExecutionProvider"],
        )
        self.input_name = self.session.get_inputs()[0].name
        self.has_seg_head = len(self.session.get_outputs()) >= 2

    def _decode_outputs(
        self,
        outputs: list[Any],
        meta: LetterboxMeta,
        latency_ms: float,
        *,
        score_floor: float,
        per_class_min: dict[str, float] | None,
        extract_masks: bool,
        extract_polygons: bool,
    ) -> tuple[
        np.ndarray,
        np.ndarray,
        np.ndarray,
        np.ndarray,
        list[int],
        list[float],
        list[list[list[list[float]]]],
        int,
        float,
    ]:
        det = np.asarray(outputs[0], dtype=np.float32)
        if det.ndim == 3 and det.shape[0] == 1:
            det = det[0]

        is_seg = self.has_seg_head and len(outputs) >= 2
        expected_seg_cols = 4 + self.num_classes + self.num_mask_coeffs
        expected_det_cols = 4 + self.num_classes
        expected_cols = expected_seg_cols if is_seg else expected_det_cols

        if (
            det.ndim == 2
            and det.shape[0] in {expected_seg_cols, expected_det_cols}
            and det.shape[1] > det.shape[0]
        ):
            det = det.T

        if det.size == 0 or det.shape[1] < expected_det_cols:
            return (
                np.zeros((0, 4), dtype=np.float32),
                np.zeros((0,), dtype=np.int64),
                np.zeros((0,), dtype=np.float32),
                np.zeros((0, self.image_size, self.image_size), dtype=bool),
                [],
                [],
                [],
                0,
                0.0,
            )

        if det.shape[1] < expected_cols:
            is_seg = False

        cls_scores = det[:, 4 : 4 + self.num_classes]
        best_yolo_cls = np.argmax(cls_scores, axis=1)
        best_scores = np.max(cls_scores, axis=1)

        keep_mask = best_scores >= float(score_floor)
        if not np.any(keep_mask):
            return (
                np.zeros((0, 4), dtype=np.float32),
                np.zeros((0,), dtype=np.int64),
                np.zeros((0,), dtype=np.float32),
                np.zeros((0, self.image_size, self.image_size), dtype=bool),
                [],
                [],
                [],
                0,
                0.0,
            )

        det_cand = det[keep_mask]
        sc_cand = best_scores[keep_mask]
        cls_cand = best_yolo_cls[keep_mask]

        cx, cy, bw, bh = det_cand[:, 0], det_cand[:, 1], det_cand[:, 2], det_cand[:, 3]
        xyxy_lb = np.stack(
            [cx - 0.5 * bw, cy - 0.5 * bh, cx + 0.5 * bw, cy + 0.5 * bh],
            axis=1,
        ).astype(np.float32)

        keep_idx = nms_boxes_numpy(
            xyxy_lb,
            sc_cand,
            iou_threshold=self.thresholds.nms_iou_threshold,
            class_ids=cls_cand,
            class_agnostic=False,
        )
        if per_class_min is not None:
            filtered_keep: list[int] = []
            for idx in keep_idx:
                vc_id = self.yolo_to_vc.get(int(cls_cand[idx]), int(cls_cand[idx]) + 1)
                cname = self.id_to_name.get(vc_id, str(vc_id))
                thr = float(per_class_min.get(cname, self.thresholds.default_min_threshold))
                if float(sc_cand[idx]) >= thr:
                    filtered_keep.append(int(idx))
            keep_idx = np.asarray(filtered_keep, dtype=np.int64)

        if len(keep_idx) > self.thresholds.max_detections_per_image:
            keep_idx = keep_idx[: self.thresholds.max_detections_per_image]

        if len(keep_idx) == 0:
            return (
                np.zeros((0, 4), dtype=np.float32),
                np.zeros((0,), dtype=np.int64),
                np.zeros((0,), dtype=np.float32),
                np.zeros((0, self.image_size, self.image_size), dtype=bool),
                [],
                [],
                [],
                0,
                0.0,
            )

        final_boxes_lb = xyxy_lb[keep_idx]
        final_scores = sc_cand[keep_idx].astype(np.float32)
        final_vc_ids = np.asarray(
            [self.yolo_to_vc.get(int(c), int(c) + 1) for c in cls_cand[keep_idx]],
            dtype=np.int64,
        )
        boxes_orig = unproject_boxes(final_boxes_lb, meta)

        if not is_seg or not extract_masks:
            masks_lb = np.zeros((len(final_boxes_lb), self.image_size, self.image_size), dtype=bool)
            if not is_seg:
                for idx, box in enumerate(final_boxes_lb):
                    bx1 = max(0, min(self.image_size, int(np.floor(float(box[0])))))
                    by1 = max(0, min(self.image_size, int(np.floor(float(box[1])))))
                    bx2 = max(0, min(self.image_size, int(np.ceil(float(box[2])))))
                    by2 = max(0, min(self.image_size, int(np.ceil(float(box[3])))))
                    if bx2 > bx1 and by2 > by1:
                        masks_lb[idx, by1:by2, bx1:bx2] = True
                per_px, per_ratio, _, union_px, union_ratio = compute_unpadded_mask_union(
                    masks_lb, meta, extract_polygons=False
                )
                return (
                    boxes_orig,
                    final_vc_ids,
                    final_scores,
                    masks_lb,
                    per_px,
                    per_ratio,
                    [[] for _ in per_px],
                    union_px,
                    union_ratio,
                )
            return (
                boxes_orig,
                final_vc_ids,
                final_scores,
                masks_lb,
                [0] * len(final_boxes_lb),
                [0.0] * len(final_boxes_lb),
                [[] for _ in final_boxes_lb],
                0,
                0.0,
            )

        proto = np.asarray(outputs[1], dtype=np.float32)
        if proto.ndim == 4 and proto.shape[0] == 1:
            proto = proto[0]
        _, ph, pw = proto.shape
        coeffs = det_cand[
            keep_idx, 4 + self.num_classes : 4 + self.num_classes + self.num_mask_coeffs
        ]
        raw_masks = _sigmoid_stable(coeffs @ proto.reshape(self.num_mask_coeffs, -1)).reshape(
            -1, ph, pw
        )

        # Crop upsampled proto masks inside each box, then unpad letterbox margins
        # and compute pixel-level mask union to prevent double-counting overlap.
        masks_lb = np.zeros((len(final_boxes_lb), self.image_size, self.image_size), dtype=bool)
        for idx, (m_low, box) in enumerate(zip(raw_masks, final_boxes_lb, strict=True)):
            bx1 = max(0, min(self.image_size, int(np.floor(float(box[0])))))
            by1 = max(0, min(self.image_size, int(np.floor(float(box[1])))))
            bx2 = max(0, min(self.image_size, int(np.ceil(float(box[2])))))
            by2 = max(0, min(self.image_size, int(np.ceil(float(box[3])))))
            if bx2 <= bx1 or by2 <= by1:
                continue
            m_up = (
                cv2.resize(
                    m_low,
                    (self.image_size, self.image_size),
                    interpolation=cv2.INTER_LINEAR,
                )
                if (ph, pw) != (self.image_size, self.image_size)
                else m_low
            )
            masks_lb[idx, by1:by2, bx1:bx2] = m_up[by1:by2, bx1:bx2] >= 0.50

        per_px, per_ratio, per_polys, union_px, union_ratio = compute_unpadded_mask_union(
            masks_lb,
            meta,
            extract_polygons=extract_polygons,
        )
        return (
            boxes_orig,
            final_vc_ids,
            final_scores,
            masks_lb,
            per_px,
            per_ratio,
            per_polys,
            union_px,
            union_ratio,
        )

    def _run_forward(
        self,
        rgb: Image.Image,
        *,
        score_floor: float,
        per_class_min: dict[str, float] | None = None,
        extract_masks: bool = True,
        extract_polygons: bool = True,
    ) -> tuple[
        np.ndarray,
        np.ndarray,
        np.ndarray,
        np.ndarray,
        LetterboxMeta,
        list[int],
        list[float],
        list[list[list[list[float]]]],
        int,
        float,
        float,
    ]:
        batch_np, meta = preprocess_image(rgb, self.pre_cfg)
        t0 = time.perf_counter()
        outputs = self.session.run(None, {self.input_name: batch_np})
        latency_ms = (time.perf_counter() - t0) * 1000.0
        decoded = self._decode_outputs(
            outputs,
            meta,
            latency_ms,
            score_floor=score_floor,
            per_class_min=per_class_min,
            extract_masks=extract_masks,
            extract_polygons=extract_polygons,
        )
        return (*decoded[:4], meta, *decoded[4:], latency_ms)

    def predict_image_bytes(
        self,
        image_bytes: bytes,
        *,
        extract_polygons: bool = True,
    ) -> VisionPrediction:
        """Run calibrated YOLO ONNX damage inference on raw raster image bytes."""
        with Image.open(io.BytesIO(image_bytes)) as img:
            img.load()
            rgb = img.convert("RGB")
            return self.predict_pil(rgb, extract_polygons=extract_polygons)

    def predict_pil(
        self,
        rgb: Image.Image,
        *,
        extract_polygons: bool = True,
    ) -> VisionPrediction:
        """Run single-pass calibrated ONNX damage inference on a PIL RGB image."""
        per_class_min = {
            cname: self.thresholds.min_threshold_for(cname)
            for cname in self.id_to_name.values()
        }
        (
            boxes_orig,
            vc_ids,
            scores,
            _masks_lb,
            meta,
            per_px,
            per_ratio,
            per_polys,
            union_px,
            union_ratio,
            latency_ms,
        ) = self._run_forward(
            rgb,
            score_floor=self.thresholds.eval_floor_threshold,
            per_class_min=per_class_min,
            extract_masks=True,
            extract_polygons=extract_polygons,
        )

        if len(vc_ids) == 0:
            return VisionPrediction(
                backend="yolo11s_seg_onnx" if self.has_seg_head else "yolo11s_det_onnx",
                model_architecture=self.architecture,
                model_sha256=self.model_sha256,
                orig_size=(meta.orig_w, meta.orig_h),
                latency_ms=round(latency_ms, 2),
                damage_detected=False,
                support_tier="none",
                severity="none",
                requires_vision_confirmation=True,
                top_confidence=0.0,
                total_mask_area_px=0,
                total_damage_area_pct=0.0,
                damage_classes=[],
                detections=[],
            )

        weak_set = set(self.thresholds.weak_classes)
        detections: list[VisionDetection] = []
        for idx, cid_val in enumerate(vc_ids):
            cid = int(cid_val)
            cname = self.id_to_name.get(cid, str(cid))
            sc = float(scores[idx])
            is_weak = cname in weak_set
            is_conf = (not is_weak) and (sc >= self.thresholds.confirmed_threshold_for(cname))
            detections.append(
                VisionDetection(
                    label=cname,
                    class_id=cid,
                    confidence=round(sc, 4),
                    bbox_xyxy=[round(float(v), 1) for v in boxes_orig[idx]],
                    mask_area_px=per_px[idx],
                    area_ratio=per_ratio[idx],
                    is_weak_class=is_weak,
                    is_confirmed_confidence=is_conf,
                    mask_polygon_norm=per_polys[idx],
                )
            )

        support_tier, severity, requires_conf = classify_support_and_severity(
            detections,
            union_ratio,
            self.thresholds,
        )
        damage_classes = sorted({d.label for d in detections})
        top_conf = max(d.confidence for d in detections)

        return VisionPrediction(
            backend="yolo11s_seg_onnx" if self.has_seg_head else "yolo11s_det_onnx",
            model_architecture=self.architecture,
            model_sha256=self.model_sha256,
            orig_size=(meta.orig_w, meta.orig_h),
            latency_ms=round(latency_ms, 2),
            damage_detected=True,
            support_tier=support_tier,
            severity=severity,
            requires_vision_confirmation=requires_conf,
            top_confidence=round(top_conf, 4),
            total_mask_area_px=union_px,
            total_damage_area_pct=round(union_ratio * 100.0, 2),
            damage_classes=damage_classes,
            detections=detections,
        )

    def predict_raw_for_eval(
        self,
        image_path: Path,
        *,
        score_floor: float = 0.01,
        extract_masks: bool = False,
    ) -> dict[str, Any]:
        """Run single forward pass returning raw boxes/labels/scores for evaluation sweeps."""
        with Image.open(image_path) as img:
            img.load()
            rgb = img.convert("RGB")
            boxes_orig, vc_ids, scores, masks_lb, meta, _, _, _, _, _, latency_ms = (
                self._run_forward(
                    rgb,
                    score_floor=score_floor,
                    extract_masks=extract_masks,
                    extract_polygons=False,
                )
            )
        return {
            "boxes_orig": boxes_orig,
            "vc_ids": vc_ids,
            "class_names": [self.id_to_name.get(int(c), str(int(c))) for c in vc_ids],
            "scores": scores,
            "masks_lb": masks_lb,
            "meta": meta,
            "latency_ms": latency_ms,
        }


_PREDICTOR_CACHE: dict[tuple[str, str, bool], YoloOnnxDamagePredictor] = {}
_CACHE_LOCK = threading.Lock()


def get_cached_predictor(
    model_dir: Path,
    *,
    thresholds_path: Path | None = None,
    verify_sha256: bool = True,
) -> YoloOnnxDamagePredictor:
    """Thread-safe singleton loader avoiding redundant ONNX session initialization."""
    resolved_model = str(Path(model_dir).resolve())
    resolved_thr = str(Path(thresholds_path).resolve()) if thresholds_path else ""
    key = (resolved_model, resolved_thr, verify_sha256)
    with _CACHE_LOCK:
        cached = _PREDICTOR_CACHE.get(key)
        if cached is not None:
            return cached
        predictor = YoloOnnxDamagePredictor(
            Path(model_dir),
            thresholds_path=thresholds_path,
            verify_sha256=verify_sha256,
        )
        _PREDICTOR_CACHE[key] = predictor
        return predictor
