"""ONNX CPU evaluator for Box & Mask mAP@0.5 + mAP@0.5:0.95 & baseline comparison."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageDraw

from yolo11_seg.seg_dataset import EXPERIMENT_DIR, ensure_parent_workspace_on_path
from yolo11_seg.seg_inference import YoloSegOnnxPredictor, unproject_letterbox_mask


def rasterize_polygons_letterbox(
    regions: list[Any],
    meta: dict[str, float],
    *,
    mask_size: int = 320,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Rasterize GT VIA polygons into binary masks & letterbox XYXY boxes at `mask_size`."""
    scale_lb = float(meta["scale"])
    pad_x = float(meta["pad_x"])
    pad_y = float(meta["pad_y"])
    scale_eval = float(mask_size) / max(1.0, float(meta["target_size"]))

    masks: list[np.ndarray] = []
    boxes_orig: list[list[float]] = []
    labels: list[int] = []

    for reg in regions:
        canvas = np.zeros((mask_size, mask_size), dtype=np.uint8)
        pts = list(getattr(reg, "polygon_points", []) or [])
        if len(pts) >= 3:
            poly = np.asarray(
                [
                    [
                        int(round((px * scale_lb + pad_x) * scale_eval)),
                        int(round((py * scale_lb + pad_y) * scale_eval)),
                    ]
                    for px, py in pts
                ],
                dtype=np.int32,
            )
            cv2.fillPoly(canvas, [poly], 1)
        else:
            x1, y1, x2, y2 = reg.bbox_xyxy
            rx1 = int(round((x1 * scale_lb + pad_x) * scale_eval))
            ry1 = int(round((y1 * scale_lb + pad_y) * scale_eval))
            rx2 = int(round((x2 * scale_lb + pad_x) * scale_eval))
            ry2 = int(round((y2 * scale_lb + pad_y) * scale_eval))
            cv2.rectangle(canvas, (rx1, ry1), (rx2, ry2), 1, thickness=-1)

        masks.append(canvas > 0)
        boxes_orig.append(list(reg.bbox_xyxy))
        labels.append(int(reg.class_id))

    if not masks:
        return (
            np.zeros((0, mask_size, mask_size), dtype=bool),
            np.zeros((0, 4), dtype=np.float32),
            np.zeros((0,), dtype=np.int64),
        )
    return (
        np.stack(masks, axis=0),
        np.asarray(boxes_orig, dtype=np.float32),
        np.asarray(labels, dtype=np.int64),
    )


def compute_mask_iou_matrix(masks_a: np.ndarray, masks_b: np.ndarray) -> np.ndarray:
    """Compute exact pairwise pixel IoU matrix of shape (len(a), len(b)) cleanly."""
    if len(masks_a) == 0 or len(masks_b) == 0:
        return np.zeros((len(masks_a), len(masks_b)), dtype=np.float32)

    a_flat = np.asarray(masks_a, dtype=bool).reshape(len(masks_a), -1).astype(np.float32)
    b_flat = np.asarray(masks_b, dtype=bool).reshape(len(masks_b), -1).astype(np.float32)
    inter = a_flat @ b_flat.T
    area_a = np.sum(a_flat, axis=1, keepdims=True)
    area_b = np.sum(b_flat, axis=1, keepdims=True).T
    union = np.maximum(1e-8, area_a + area_b - inter)
    return (inter / union).astype(np.float32)


def compute_coco_ap_for_mode(
    predictions: list[dict[str, Any]],
    targets: list[dict[str, Any]],
    *,
    class_ids: list[int],
    id_to_name: dict[int, str],
    iou_thresholds: list[float],
    mode: str = "box",
    score_threshold: float = 0.25,
) -> dict[str, Any]:
    """Compute mAP@0.50, mAP@0.50:0.95, and per-class AP/P/R/F1 for 'box' or 'mask'."""
    ensure_parent_workspace_on_path()
    from src.evaluate import compute_box_iou_matrix  # noqa: PLC0415

    # Precompute pairwise IoU matrices per (image, class) ONCE cleanly across all IoU thresholds
    per_class: dict[str, dict[str, Any]] = {}
    ap50_values: list[float] = []
    ap50_95_values: list[float] = []
    tot_tp = tot_fp = tot_fn = 0

    for cid in class_ids:
        cname = id_to_name.get(cid, str(cid))
        all_preds: list[tuple[int, float, int]] = []  # (img_idx, score, local_pred_idx)
        gt_counts: dict[int, int] = {}
        iou_cache: dict[tuple[int, int, int], float] = {}
        total_gt = 0

        for img_idx, (pred, tgt) in enumerate(zip(predictions, targets, strict=True)):
            gt_mask = tgt["labels"] == cid
            p_mask = pred["labels"] == cid
            n_gt = int(np.sum(gt_mask))
            gt_counts[img_idx] = n_gt
            total_gt += n_gt

            if not np.any(p_mask):
                continue

            p_scores = pred["scores"][p_mask]
            if mode == "mask":
                p_items = pred["masks"][p_mask]
                gt_items = tgt["masks"][gt_mask]
                ious = compute_mask_iou_matrix(p_items, gt_items) if n_gt > 0 else None
            else:
                p_items = pred["boxes"][p_mask]
                gt_items = tgt["boxes"][gt_mask]
                ious = compute_box_iou_matrix(p_items, gt_items) if n_gt > 0 else None

            for li, sc in enumerate(p_scores):
                all_preds.append((img_idx, float(sc), li))
                if ious is not None:
                    for gi in range(n_gt):
                        iou_cache[(img_idx, li, gi)] = float(ious[li, gi])

        all_preds.sort(key=lambda x: x[1], reverse=True)
        aps_by_thr: list[float] = []

        op_tp = op_fp = 0
        for thr_idx, iou_thr in enumerate(iou_thresholds):
            matched_gt: dict[int, np.ndarray] = {
                im_i: np.zeros(gt_counts[im_i], dtype=bool) for im_i in range(len(targets))
            }
            tp = np.zeros(len(all_preds), dtype=np.float32)
            fp = np.zeros(len(all_preds), dtype=np.float32)

            for idx, (im_i, _, li) in enumerate(all_preds):
                n_gt = gt_counts[im_i]
                if n_gt == 0:
                    fp[idx] = 1.0
                    continue
                best_j = -1
                best_iou = float(iou_thr)
                m_arr = matched_gt[im_i]
                for gi in range(n_gt):
                    if not m_arr[gi]:
                        val = iou_cache.get((im_i, li, gi), 0.0)
                        if val >= best_iou:
                            best_iou = val
                            best_j = gi
                if best_j >= 0:
                    m_arr[best_j] = True
                    tp[idx] = 1.0
                else:
                    fp[idx] = 1.0

            cum_tp = np.cumsum(tp)
            cum_fp = np.cumsum(fp)
            rec = cum_tp / max(1, total_gt)
            prec = cum_tp / np.maximum(1.0, cum_tp + cum_fp)
            mrec = np.concatenate(([0.0], rec, [1.0]))
            mpre = np.concatenate(([1.0], prec, [0.0]))
            for k in range(len(mpre) - 2, -1, -1):
                mpre[k] = max(mpre[k], mpre[k + 1])
            chg = np.where(mrec[1:] != mrec[:-1])[0]
            ap = float(np.sum((mrec[chg + 1] - mrec[chg]) * mpre[chg + 1]))
            aps_by_thr.append(ap)

            if thr_idx == 0:
                op_mask = np.asarray([p[1] >= score_threshold for p in all_preds], dtype=bool)
                op_tp = int(np.sum(tp[op_mask])) if len(all_preds) else 0
                op_fp = int(np.sum(fp[op_mask])) if len(all_preds) else 0

        ap50 = aps_by_thr[0] if aps_by_thr else 0.0
        ap_all = float(np.mean(aps_by_thr)) if aps_by_thr else 0.0
        if total_gt > 0:
            ap50_values.append(ap50)
            ap50_95_values.append(ap_all)

        op_fn = max(0, total_gt - op_tp)
        op_prec = op_tp / (op_tp + op_fp) if (op_tp + op_fp) > 0 else 0.0
        op_rec = op_tp / total_gt if total_gt > 0 else 0.0
        op_f1 = (2 * op_prec * op_rec / (op_prec + op_rec)) if (op_prec + op_rec) > 0 else 0.0

        tot_tp += op_tp
        tot_fp += op_fp
        tot_fn += op_fn

        per_class[cname] = {
            "gt_instances": total_gt,
            "ap_50": round(ap50, 4) if total_gt > 0 else None,
            "ap_50_95": round(ap_all, 4) if total_gt > 0 else None,
            "tp": op_tp,
            "fp": op_fp,
            "fn": op_fn,
            "precision": round(op_prec, 4),
            "recall": round(op_rec, 4),
            "f1": round(op_f1, 4),
        }

    micro_p = tot_tp / (tot_tp + tot_fp) if (tot_tp + tot_fp) > 0 else 0.0
    micro_r = tot_tp / (tot_tp + tot_fn) if (tot_tp + tot_fn) > 0 else 0.0
    micro_f1 = (2 * micro_p * micro_r / (micro_p + micro_r)) if (micro_p + micro_r) > 0 else 0.0
    return {
        "map_50": round(float(np.mean(ap50_values)) if ap50_values else 0.0, 4),
        "map_50_95": round(float(np.mean(ap50_95_values)) if ap50_95_values else 0.0, 4),
        "operating_threshold": float(score_threshold),
        "micro_tp": tot_tp,
        "micro_fp": tot_fp,
        "micro_fn": tot_fn,
        "micro_precision": round(micro_p, 4),
        "micro_recall": round(micro_r, 4),
        "micro_f1": round(micro_f1, 4),
        "per_class": per_class,
    }


def evaluate_seg_onnx_vs_baseline(
    predictor: YoloSegOnnxPredictor,
    test_records: list[Any],
    exp_cfg: dict[str, Any],
    mapping: dict[str, Any],
    *,
    val_records_for_calibration: list[Any] | None = None,
    negative_records: list[Any] | None = None,
    operating_threshold: float | None = None,
    max_images: int | None = None,
    exp_dir: Path = EXPERIMENT_DIR,
    save_metrics_path: Path | None = None,
) -> dict[str, Any]:
    """Run independent CPU ONNX Box+Mask evaluation and compare directly to baseline YOLO11s."""
    ensure_parent_workspace_on_path()
    from src.evaluate import calibrate_confidence_threshold  # noqa: PLC0415
    from src.utils import get_id_to_class_name  # noqa: PLC0415

    eval_cfg = exp_cfg.get("evaluation", {})
    iou_thrs = [
        float(x)
        for x in eval_cfg.get(
            "iou_thresholds_coco", [0.50, 0.55, 0.60, 0.65, 0.70, 0.75, 0.80, 0.85, 0.90, 0.95]
        )
    ]
    raw_thr = float(eval_cfg.get("eval_raw_score_threshold", 0.01))
    mask_eval_res = int(eval_cfg.get("mask_eval_resolution", 320))
    candidates = [
        float(x) for x in eval_cfg.get("calibration_candidates", [0.15, 0.20, 0.25, 0.30, 0.35])
    ]
    id_to_name = get_id_to_class_name(mapping)
    class_ids = [int(c["id"]) for c in mapping.get("classes", [])]

    def _collect(
        recs: list[Any], *, include_masks: bool = True
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[float]]:
        preds: list[dict[str, Any]] = []
        tgts: list[dict[str, Any]] = []
        lats: list[float] = []
        for rec in recs:
            raw = predictor.predict_raw(
                rec.image_path,
                min_score=raw_thr,
                mask_eval_size=mask_eval_res,
                compute_masks=include_masks,
            )
            lats.append(float(raw["latency_ms"]))
            if include_masks:
                gt_masks, gt_boxes, gt_labels = rasterize_polygons_letterbox(
                    rec.regions, raw["meta"], mask_size=mask_eval_res
                )
            else:
                gt_masks = np.zeros((0, mask_eval_res, mask_eval_res), dtype=bool)
                gt_boxes = (
                    np.asarray([r.bbox_xyxy for r in rec.regions], dtype=np.float32)
                    if rec.regions
                    else np.zeros((0, 4), dtype=np.float32)
                )
                gt_labels = (
                    np.asarray([int(r.class_id) for r in rec.regions], dtype=np.int64)
                    if rec.regions
                    else np.zeros((0,), dtype=np.int64)
                )
            preds.append(
                {
                    "boxes": raw["boxes_orig"],
                    "masks": raw["masks_eval"],
                    "labels": raw["labels"],
                    "scores": raw["scores"],
                }
            )
            tgts.append({"boxes": gt_boxes, "masks": gt_masks, "labels": gt_labels})
        return preds, tgts, lats

    cal_report = None
    chosen_thr = float(operating_threshold if operating_threshold is not None else 0.25)
    if val_records_for_calibration:
        v_sub = (
            val_records_for_calibration[:max_images]
            if max_images
            else val_records_for_calibration
        )
        v_preds, v_tgts, _ = _collect(v_sub, include_masks=False)
        cal_report = calibrate_confidence_threshold(
            v_preds, v_tgts, candidates=candidates, class_ids=class_ids, id_to_name=id_to_name
        )
        del v_preds, v_tgts
        if operating_threshold is None:
            chosen_thr = float(cal_report["selected_threshold"])

    eval_recs = test_records[:max_images] if max_images else test_records
    t_preds, t_tgts, latencies = _collect(eval_recs, include_masks=True)

    box_metrics = compute_coco_ap_for_mode(
        t_preds,
        t_tgts,
        class_ids=class_ids,
        id_to_name=id_to_name,
        iou_thresholds=iou_thrs,
        mode="box",
        score_threshold=chosen_thr,
    )
    mask_metrics = compute_coco_ap_for_mode(
        t_preds,
        t_tgts,
        class_ids=class_ids,
        id_to_name=id_to_name,
        iou_thresholds=iou_thrs,
        mode="mask",
        score_threshold=chosen_thr,
    )

    # Separated clean-car negative-control check
    neg_report: dict[str, Any] = {
        "status": "not_provided",
        "images": 0,
        "specificity_verified": False,
        "limitation_note": (
            "Insufficient clean/undamaged car photos provided; clean-car specificity "
            "cannot be claimed as validated."
        ),
    }
    if negative_records:
        neg_tn = neg_fp = 0
        for neg in negative_records:
            res = predictor.predict_raw(
                neg.image_path, min_score=chosen_thr, mask_eval_size=mask_eval_res
            )
            latencies.append(float(res["latency_ms"]))
            if len(res["labels"]) > 0:
                neg_fp += 1
            else:
                neg_tn += 1
        n_neg = len(negative_records)
        neg_report = {
            "status": "evaluated",
            "images": n_neg,
            "tn": neg_tn,
            "fp": neg_fp,
            "clean_car_false_positive_rate": round(neg_fp / n_neg, 4),
            "specificity": round(neg_tn / n_neg, 4),
            "specificity_verified": True,
        }

    # Compare vs existing YOLO11s detection baseline (checking primary + Drive fallback path)
    exp_meta = exp_cfg.get("experiment", {})
    base_cands = [
        exp_meta.get("baseline_eval_metrics", ""),
        exp_meta.get("baseline_eval_fallback", ""),
    ]
    base_path = next(
        (
            (exp_dir / str(rel)).resolve()
            for rel in base_cands
            if rel and (exp_dir / str(rel)).exists()
        ),
        None,
    )
    comparison = None
    if base_path and base_path.exists():
        base = json.loads(base_path.read_text(encoding="utf-8"))
        b_det = base.get("detection_metrics", {})
        b_pc = b_det.get("per_class", {})
        cls_deltas = {}
        eval_classes = (
            "scratch",
            "dent",
            "torn",
            "broken_glass",
            "broken_lights",
            "lost_parts",
            "punctured",
        )
        for c in eval_classes:
            old_ap = float(b_pc.get(c, {}).get("ap_50") or 0.0)
            new_box_ap = float(box_metrics["per_class"].get(c, {}).get("ap_50") or 0.0)
            new_mask_ap = float(mask_metrics["per_class"].get(c, {}).get("ap_50") or 0.0)
            cls_deltas[c] = {
                "baseline_box_ap50": old_ap,
                "seg_box_ap50": new_box_ap,
                "box_delta": round(new_box_ap - old_ap, 4),
                "seg_mask_ap50": new_mask_ap,
            }
        comparison = {
            "baseline_box_map50": float(b_det.get("map_50", 0.0)),
            "seg_box_map50": box_metrics["map_50"],
            "box_map50_delta": round(box_metrics["map_50"] - float(b_det.get("map_50", 0.0)), 4),
            "seg_mask_map50": mask_metrics["map_50"],
            "per_class_delta": cls_deltas,
        }

    report = {
        "experiment": "yolo11s_seg_7h",
        "backend": "onnxruntime_cpu",
        "images_evaluated": len(eval_recs),
        "operating_threshold": chosen_thr,
        "val_calibration": cal_report,
        "box_metrics": box_metrics,
        "mask_metrics": mask_metrics,
        "negative_controls": neg_report,
        "baseline_comparison": comparison,
        "latency_cpu_ms": {
            "mean": round(float(np.mean(latencies)) if latencies else 0.0, 2),
            "p95": round(float(np.percentile(latencies, 95)) if latencies else 0.0, 2),
        },
    }
    if save_metrics_path is not None:
        save_metrics_path.parent.mkdir(parents=True, exist_ok=True)
        save_metrics_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def save_seg_comparison_visualizations(
    predictor: YoloSegOnnxPredictor,
    records: list[Any],
    output_dir: Path,
    *,
    num_samples: int = 8,
    score_threshold: float = 0.25,
) -> list[Path]:
    """Render Original | GT Polygons (Green) | ONNX Predicted Masks + Boxes (Red/Cyan) strips."""
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []

    for idx, rec in enumerate(records[:num_samples]):
        raw = predictor.predict_raw(rec.image_path, min_score=score_threshold)
        with Image.open(rec.image_path) as im:
            orig_rgb = im.convert("RGB")
        w, h = orig_rgb.size

        # GT panel with translucent polygon fill + green outline
        gt_np = np.asarray(orig_rgb, dtype=np.uint8).copy()
        gt_overlay = gt_np.copy()
        for reg in rec.regions:
            pts = list(getattr(reg, "polygon_points", []) or [])
            if len(pts) >= 3:
                arr = np.asarray(
                    [[int(round(px)), int(round(py))] for px, py in pts], dtype=np.int32
                )
                cv2.fillPoly(gt_overlay, [arr], (34, 197, 94))
                cv2.polylines(gt_np, [arr], isClosed=True, color=(34, 197, 94), thickness=3)
        gt_blend = Image.fromarray(((0.65 * gt_np) + (0.35 * gt_overlay)).astype(np.uint8))
        gt_draw = ImageDraw.Draw(gt_blend)
        for reg in rec.regions:
            gt_draw.text(
                (reg.bbox_xyxy[0] + 4, max(0.0, reg.bbox_xyxy[1] - 14)),
                f"GT:{reg.canonical_label}",
                fill=(34, 197, 94),
            )

        # Predicted panel with ONNX masks projected back to original WxH
        pr_np = np.asarray(orig_rgb, dtype=np.uint8).copy()
        pr_overlay = pr_np.copy()
        for m_lb in raw["masks_eval"]:
            m_orig = unproject_letterbox_mask(m_lb, raw["meta"])
            pr_overlay[m_orig] = np.array([239, 68, 68], dtype=np.uint8)
        pr_blend = Image.fromarray(((0.62 * pr_np) + (0.38 * pr_overlay)).astype(np.uint8))
        pr_draw = ImageDraw.Draw(pr_blend)
        for bx, lbl, sc in zip(raw["boxes_orig"], raw["labels"], raw["scores"], strict=True):
            cname = predictor.id_to_name.get(int(lbl), str(lbl))
            pr_draw.rectangle(bx.tolist(), outline=(239, 68, 68), width=3)
            pr_draw.text((bx[0] + 4, bx[1] + 4), f"{cname} {float(sc):.2f}", fill=(239, 68, 68))

        strip = Image.new("RGB", (w * 3, h), color=(24, 24, 27))
        strip.paste(orig_rgb, (0, 0))
        strip.paste(gt_blend, (w, 0))
        strip.paste(pr_blend, (w * 2, 0))

        out_path = out_dir / f"seg_compare_{idx:02d}_{rec.filename}"
        strip.save(out_path)
        saved.append(out_path)

    return saved
