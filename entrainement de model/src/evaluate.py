"""Object detection (mAP@0.5, confusion matrix, val calibration) & separated image triage eval."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from src.dataset import ImageRecord, VehiDETorchDataset
from src.inference import VeriClaimDamagePredictor, detections_to_vericlaim_payload
from src.preprocessing import unproject_boxes
from src.utils import get_id_to_class_name


def compute_box_iou_matrix(boxes_a: np.ndarray, boxes_b: np.ndarray) -> np.ndarray:
    """Compute pairwise XYXY IoU matrix of shape (len(a), len(b))."""
    if len(boxes_a) == 0 or len(boxes_b) == 0:
        return np.zeros((len(boxes_a), len(boxes_b)), dtype=np.float32)

    a = np.asarray(boxes_a, dtype=np.float32).reshape(-1, 4)
    b = np.asarray(boxes_b, dtype=np.float32).reshape(-1, 4)

    x1 = np.maximum(a[:, None, 0], b[None, :, 0])
    y1 = np.maximum(a[:, None, 1], b[None, :, 1])
    x2 = np.minimum(a[:, None, 2], b[None, :, 2])
    y2 = np.minimum(a[:, None, 3], b[None, :, 3])

    inter = np.maximum(0.0, x2 - x1) * np.maximum(0.0, y2 - y1)
    area_a = np.maximum(0.0, a[:, 2] - a[:, 0]) * np.maximum(0.0, a[:, 3] - a[:, 1])
    area_b = np.maximum(0.0, b[:, 2] - b[:, 0]) * np.maximum(0.0, b[:, 3] - b[:, 1])
    union = np.maximum(1e-8, area_a[:, None] + area_b[None, :] - inter)
    return (inter / union).astype(np.float32)


def compute_voc_map_50(
    predictions: list[dict[str, np.ndarray]],
    targets: list[dict[str, np.ndarray]],
    *,
    class_ids: list[int],
    id_to_name: dict[int, str],
    iou_threshold: float = 0.50,
    score_threshold: float = 0.25,
) -> dict[str, Any]:
    """Compute VOC-style AP@0.5, per-class & micro Precision/Recall/F1 in pure NumPy."""
    per_class: dict[str, dict[str, Any]] = {}
    ap_values: list[float] = []
    tot_tp = tot_fp = tot_fn = 0

    for cid in class_ids:
        cname = id_to_name.get(cid, str(cid))
        all_preds: list[tuple[int, float, np.ndarray]] = []
        gt_by_img: dict[int, tuple[np.ndarray, np.ndarray]] = {}
        total_gt = 0

        for img_idx, (pred, tgt) in enumerate(zip(predictions, targets, strict=True)):
            gt_mask = tgt["labels"] == cid
            gt_boxes = tgt["boxes"][gt_mask]
            gt_by_img[img_idx] = (gt_boxes, np.zeros(len(gt_boxes), dtype=bool))
            total_gt += len(gt_boxes)

            p_mask = pred["labels"] == cid
            for box, sc in zip(pred["boxes"][p_mask], pred["scores"][p_mask], strict=True):
                all_preds.append((img_idx, float(sc), box))

        all_preds.sort(key=lambda item: item[1], reverse=True)
        tp = np.zeros(len(all_preds), dtype=np.float32)
        fp = np.zeros(len(all_preds), dtype=np.float32)

        for idx, (img_idx, _, pbox) in enumerate(all_preds):
            gt_boxes, matched = gt_by_img[img_idx]
            if len(gt_boxes) == 0:
                fp[idx] = 1.0
                continue
            ious = compute_box_iou_matrix(pbox[None, :], gt_boxes)[0]
            best_j = int(np.argmax(ious))
            if ious[best_j] >= iou_threshold and not matched[best_j]:
                tp[idx] = 1.0
                matched[best_j] = True
            else:
                fp[idx] = 1.0

        cum_tp = np.cumsum(tp)
        cum_fp = np.cumsum(fp)
        recalls = cum_tp / max(1, total_gt)
        precisions = cum_tp / np.maximum(1.0, cum_tp + cum_fp)

        mrec = np.concatenate(([0.0], recalls, [1.0]))
        mpre = np.concatenate(([1.0], precisions, [0.0]))
        for i in range(len(mpre) - 2, -1, -1):
            mpre[i] = max(mpre[i], mpre[i + 1])
        idx_change = np.where(mrec[1:] != mrec[:-1])[0]
        ap = float(np.sum((mrec[idx_change + 1] - mrec[idx_change]) * mpre[idx_change + 1]))

        if total_gt > 0:
            ap_values.append(ap)

        op_mask = np.array([p[1] >= score_threshold for p in all_preds], dtype=bool)
        op_tp = int(np.sum(tp[op_mask])) if len(all_preds) else 0
        op_fp = int(np.sum(fp[op_mask])) if len(all_preds) else 0
        op_fn = max(0, total_gt - op_tp)
        op_prec = op_tp / (op_tp + op_fp) if (op_tp + op_fp) > 0 else 0.0
        op_rec = op_tp / total_gt if total_gt > 0 else 0.0
        op_f1 = (2 * op_prec * op_rec / (op_prec + op_rec)) if (op_prec + op_rec) > 0 else 0.0

        tot_tp += op_tp
        tot_fp += op_fp
        tot_fn += op_fn

        per_class[cname] = {
            "gt_instances": total_gt,
            "ap_50": round(ap, 4) if total_gt > 0 else None,
            "tp": op_tp,
            "fp": op_fp,
            "fn": op_fn,
            "precision": round(op_prec, 4),
            "recall": round(op_rec, 4),
            "f1": round(op_f1, 4),
        }

    mean_ap = float(np.mean(ap_values)) if ap_values else 0.0
    micro_p = tot_tp / (tot_tp + tot_fp) if (tot_tp + tot_fp) > 0 else 0.0
    micro_r = tot_tp / (tot_tp + tot_fn) if (tot_tp + tot_fn) > 0 else 0.0
    micro_f1 = (2 * micro_p * micro_r / (micro_p + micro_r)) if (micro_p + micro_r) > 0 else 0.0
    return {
        "map_50": round(mean_ap, 4),
        "operating_threshold": float(score_threshold),
        "micro_tp": tot_tp,
        "micro_fp": tot_fp,
        "micro_fn": tot_fn,
        "micro_precision": round(micro_p, 4),
        "micro_recall": round(micro_r, 4),
        "micro_f1": round(micro_f1, 4),
        "per_class": per_class,
    }


def compute_detection_confusion_matrix(
    predictions: list[dict[str, np.ndarray]],
    targets: list[dict[str, np.ndarray]],
    *,
    class_ids: list[int],
    id_to_name: dict[int, str],
    iou_threshold: float = 0.50,
    score_threshold: float = 0.25,
) -> dict[str, Any]:
    """Compute (K+1)x(K+1) object-detection confusion matrix rows=GT, cols=Pred + bg/miss."""
    cid_to_idx = {cid: i for i, cid in enumerate(class_ids)}
    k = len(class_ids)
    bg_idx = k
    labels = [id_to_name.get(cid, str(cid)) for cid in class_ids] + ["background_or_missed"]
    mat = np.zeros((k + 1, k + 1), dtype=np.int64)

    for pred, tgt in zip(predictions, targets, strict=True):
        gt_boxes = np.asarray(tgt["boxes"], dtype=np.float32).reshape(-1, 4)
        gt_labels = np.asarray(tgt["labels"], dtype=np.int64).reshape(-1)

        p_scores = np.asarray(pred["scores"], dtype=np.float32).reshape(-1)
        keep = p_scores >= float(score_threshold)
        p_boxes = np.asarray(pred["boxes"], dtype=np.float32).reshape(-1, 4)[keep]
        p_labels = np.asarray(pred["labels"], dtype=np.int64).reshape(-1)[keep]
        p_scores_kept = p_scores[keep]

        # Sort predictions descending so confident detections claim best matching GT box
        order = np.argsort(-p_scores_kept) if len(p_scores_kept) else np.zeros((0,), dtype=np.int64)
        gt_matched = np.zeros(len(gt_boxes), dtype=bool)

        for pi in order:
            p_cid = int(p_labels[pi])
            p_col = cid_to_idx.get(p_cid, bg_idx)
            if len(gt_boxes) == 0:
                mat[bg_idx, p_col] += 1
                continue
            ious = compute_box_iou_matrix(p_boxes[pi : pi + 1], gt_boxes)[0]
            # Prefer highest IoU unmatched GT box
            best_gt = -1
            best_iou = float(iou_threshold)
            for gi in range(len(gt_boxes)):
                if not gt_matched[gi] and float(ious[gi]) >= best_iou:
                    best_iou = float(ious[gi])
                    best_gt = gi
            if best_gt >= 0:
                gt_matched[best_gt] = True
                gt_row = cid_to_idx.get(int(gt_labels[best_gt]), bg_idx)
                mat[gt_row, p_col] += 1
            else:
                mat[bg_idx, p_col] += 1

        for gi in range(len(gt_boxes)):
            if not gt_matched[gi]:
                gt_row = cid_to_idx.get(int(gt_labels[gi]), bg_idx)
                mat[gt_row, bg_idx] += 1

    return {
        "labels": labels,
        "matrix": mat.tolist(),
        "total_gt_boxes": int(np.sum(mat[:k, :])),
        "total_pred_boxes": int(np.sum(mat[:, :k])),
        "exact_class_and_loc_tp": int(sum(mat[i, i] for i in range(k))),
    }


def calibrate_confidence_threshold(
    predictions: list[dict[str, np.ndarray]],
    targets: list[dict[str, np.ndarray]],
    *,
    candidates: list[float],
    class_ids: list[int],
    id_to_name: dict[int, str],
    iou_threshold: float = 0.50,
) -> dict[str, Any]:
    """Select optimal operating score threshold strictly on the validation set."""
    sweep: list[dict[str, Any]] = []
    best_thr = float(candidates[0]) if candidates else 0.25
    best_f1 = -1.0

    for thr in candidates:
        res = compute_voc_map_50(
            predictions,
            targets,
            class_ids=class_ids,
            id_to_name=id_to_name,
            iou_threshold=iou_threshold,
            score_threshold=float(thr),
        )
        sweep.append(
            {
                "threshold": float(thr),
                "micro_precision": res["micro_precision"],
                "micro_recall": res["micro_recall"],
                "micro_f1": res["micro_f1"],
                "tp": res["micro_tp"],
                "fp": res["micro_fp"],
                "fn": res["micro_fn"],
            }
        )
        if res["micro_f1"] > best_f1:
            best_f1 = float(res["micro_f1"])
            best_thr = float(thr)

    return {
        "selected_threshold": best_thr,
        "best_val_micro_f1": round(max(0.0, best_f1), 4),
        "sweep": sweep,
    }


def _collect_raw_predictions_from_predictor(
    predictor: VeriClaimDamagePredictor,
    records: list[ImageRecord],
    *,
    raw_score_threshold: float = 0.01,
) -> tuple[list[dict[str, np.ndarray]], list[dict[str, np.ndarray]], list[float]]:
    preds: list[dict[str, np.ndarray]] = []
    tgts: list[dict[str, np.ndarray]] = []
    latencies: list[float] = []

    for rec in records:
        raw = predictor.predict_raw(rec.image_path, min_score=raw_score_threshold)
        latencies.append(float(raw["latency_ms"]))
        preds.append(
            {
                "boxes": raw["boxes_orig"],
                "labels": raw["labels"],
                "scores": raw["scores"],
            }
        )
        gt_boxes = (
            np.asarray([r.bbox_xyxy for r in rec.regions], dtype=np.float32)
            if rec.regions
            else np.zeros((0, 4), dtype=np.float32)
        )
        gt_labels = (
            np.asarray([r.class_id for r in rec.regions], dtype=np.int64)
            if rec.regions
            else np.zeros((0,), dtype=np.int64)
        )
        tgts.append({"boxes": gt_boxes, "labels": gt_labels})
    return preds, tgts, latencies


def evaluate_predictor_on_records(
    predictor: VeriClaimDamagePredictor,
    test_records: list[ImageRecord],
    cfg: dict[str, Any],
    mapping: dict[str, Any],
    *,
    val_records_for_calibration: list[ImageRecord] | None = None,
    negative_records: list[ImageRecord] | None = None,
    operating_threshold: float | None = None,
    max_images: int | None = None,
    save_metrics_path: Path | None = None,
) -> dict[str, Any]:
    """Run independent CPU ONNX evaluation: mAP@50, confusion matrix, val calibration & triage."""
    eval_cfg = cfg.get("evaluation", {})
    iou_thr = float(eval_cfg.get("iou_threshold", 0.50))
    raw_thr = float(eval_cfg.get("eval_raw_score_threshold", 0.01))
    candidates = [
        float(x) for x in eval_cfg.get("calibration_candidates", [0.20, 0.25, 0.30, 0.35])
    ]
    id_to_name = get_id_to_class_name(mapping)
    class_ids = [int(c["id"]) for c in mapping.get("classes", [])]

    calibration_report: dict[str, Any] | None = None
    chosen_thr = float(
        operating_threshold
        if operating_threshold is not None
        else eval_cfg.get("damage_presence_threshold", 0.25)
    )
    if val_records_for_calibration:
        val_sub = (
            val_records_for_calibration[:max_images]
            if max_images is not None
            else val_records_for_calibration
        )
        v_preds, v_tgts, _ = _collect_raw_predictions_from_predictor(
            predictor, val_sub, raw_score_threshold=raw_thr
        )
        calibration_report = calibrate_confidence_threshold(
            v_preds,
            v_tgts,
            candidates=candidates,
            class_ids=class_ids,
            id_to_name=id_to_name,
            iou_threshold=iou_thr,
        )
        if operating_threshold is None:
            chosen_thr = float(calibration_report["selected_threshold"])

    eval_recs = test_records[:max_images] if max_images is not None else test_records
    t_preds, t_tgts, latencies = _collect_raw_predictions_from_predictor(
        predictor, eval_recs, raw_score_threshold=raw_thr
    )

    det_metrics = compute_voc_map_50(
        t_preds,
        t_tgts,
        class_ids=class_ids,
        id_to_name=id_to_name,
        iou_threshold=iou_thr,
        score_threshold=chosen_thr,
    )
    confusion = compute_detection_confusion_matrix(
        t_preds,
        t_tgts,
        class_ids=class_ids,
        id_to_name=id_to_name,
        iou_threshold=iou_thr,
        score_threshold=chosen_thr,
    )

    # Separated Image-Level VeriClaim Triage on VehiDE test records
    veh_tp = veh_fp = veh_fn = veh_tn = 0
    sev_exact = sev_within_one = 0
    sev_order = {"none": 0, "minor": 1, "moderate": 2, "severe": 3}

    for rec, pred in zip(eval_recs, t_preds, strict=True):
        keep = pred["scores"] >= chosen_thr
        dets = [
            {
                "class_id": int(lbl),
                "damage_type": id_to_name.get(int(lbl), str(lbl)),
                "confidence": float(sc),
                "bbox_xyxy": [round(float(x), 1) for x in bx],
            }
            for bx, lbl, sc in zip(
                pred["boxes"][keep], pred["labels"][keep], pred["scores"][keep], strict=True
            )
        ]
        pred_vc = detections_to_vericlaim_payload(
            dets, image_width=rec.width, image_height=rec.height, mapping=mapping
        )
        gt_dets = [
            {
                "class_id": int(r.class_id),
                "damage_type": r.canonical_label,
                "confidence": 1.0,
                "bbox_xyxy": list(r.bbox_xyxy),
            }
            for r in rec.regions
        ]
        gt_vc = detections_to_vericlaim_payload(
            gt_dets, image_width=rec.width, image_height=rec.height, mapping=mapping
        )

        gt_has = bool(gt_vc["damage_detected"])
        pred_has = bool(pred_vc["damage_detected"])
        if gt_has and pred_has:
            veh_tp += 1
        elif not gt_has and pred_has:
            veh_fp += 1
        elif gt_has and not pred_has:
            veh_fn += 1
        else:
            veh_tn += 1

        diff = abs(sev_order[str(pred_vc["severity"])] - sev_order[str(gt_vc["severity"])])
        if diff == 0:
            sev_exact += 1
        if diff <= 1:
            sev_within_one += 1

    # Negative Control Evaluation (Clean intact cars evaluated separately)
    neg_tp = neg_fp = neg_fn = neg_tn = 0
    neg_report: dict[str, Any] = {"status": "not_provided", "images": 0}
    if negative_records:
        for neg in negative_records:
            res = predictor.predict_image(neg.image_path, score_threshold=chosen_thr)
            latencies.append(float(res.get("latency_ms", 0.0)))
            if res["damage_detected"]:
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
        }

    comb_tp = veh_tp + neg_tp
    comb_fp = veh_fp + neg_fp
    comb_fn = veh_fn + neg_fn
    comb_tn = veh_tn + neg_tn
    comb_total = max(1, comb_tp + comb_fp + comb_fn + comb_tn)
    comb_p = comb_tp / (comb_tp + comb_fp) if (comb_tp + comb_fp) > 0 else 0.0
    comb_r = comb_tp / (comb_tp + comb_fn) if (comb_tp + comb_fn) > 0 else 0.0
    comb_f1 = (2 * comb_p * comb_r / (comb_p + comb_r)) if (comb_p + comb_r) > 0 else 0.0

    n_eval = max(1, len(eval_recs))
    report = {
        "backend": predictor.backend,
        "model_family": predictor.model_family,
        "images_evaluated": len(eval_recs),
        "operating_threshold": chosen_thr,
        "val_calibration": calibration_report,
        "detection_metrics": det_metrics,
        "detection_confusion_matrix": confusion,
        "image_triage_metrics": {
            "vehide_damaged_split": {
                "images": len(eval_recs),
                "tp": veh_tp,
                "fp": veh_fp,
                "fn": veh_fn,
                "tn": veh_tn,
                "damage_recall": round(veh_tp / n_eval, 4),
                "severity_exact_accuracy": round(sev_exact / n_eval, 4),
                "severity_within_one_accuracy": round(sev_within_one / n_eval, 4),
                "structural_note": (
                    "VehiDE contains 0 intact car images when empty=0; "
                    "True Negatives require separate negative_controls."
                ),
            },
            "negative_controls": neg_report,
            "combined_triage": {
                "tp": comb_tp,
                "fp": comb_fp,
                "fn": comb_fn,
                "tn": comb_tn,
                "accuracy": round((comb_tp + comb_tn) / comb_total, 4),
                "precision": round(comb_p, 4),
                "recall": round(comb_r, 4),
                "f1": round(comb_f1, 4),
                "specificity_verified": bool(negative_records),
            },
        },
        "latency_cpu_ms": {
            "mean": round(float(np.mean(latencies)) if latencies else 0.0, 2),
            "p95": round(float(np.percentile(latencies, 95)) if latencies else 0.0, 2),
        },
    }

    if save_metrics_path is not None:
        save_metrics_path.parent.mkdir(parents=True, exist_ok=True)
        save_metrics_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    return report


def evaluate_detector(
    model: Any,
    dataset: VehiDETorchDataset,
    cfg: dict[str, Any],
    mapping: dict[str, Any],
    *,
    max_images: int | None = None,
    save_metrics_path: Path | None = None,
) -> dict[str, Any]:
    """TorchVision PyTorch CPU evaluation preserved for fallback compatibility."""
    import torch  # noqa: PLC0415

    eval_cfg = cfg.get("evaluation", {})
    score_thr = float(eval_cfg.get("damage_presence_threshold", 0.35))
    id_to_name = get_id_to_class_name(mapping)
    class_ids = [int(c["id"]) for c in mapping.get("classes", [])]

    model.eval()
    limit = min(len(dataset), max_images) if max_images is not None else len(dataset)

    preds_list: list[dict[str, np.ndarray]] = []
    tgts_list: list[dict[str, np.ndarray]] = []
    latencies_ms: list[float] = []

    dmg_tp = dmg_fp = dmg_fn = dmg_tn = 0
    sev_exact = sev_within_one = 0
    sev_order = {"none": 0, "minor": 1, "moderate": 2, "severe": 3}

    with torch.no_grad():
        for idx in range(limit):
            rec = dataset.records[idx]
            chw, gt_boxes_lb, gt_labels_np, meta = dataset.get_numpy_sample(idx)
            img_tensor = torch.from_numpy(chw)

            t0 = time.perf_counter()
            out = model([img_tensor])[0]
            latencies_ms.append((time.perf_counter() - t0) * 1000.0)

            p_boxes = out["boxes"].detach().cpu().numpy().astype(np.float32)
            p_labels = out["labels"].detach().cpu().numpy().astype(np.int64)
            p_scores = out["scores"].detach().cpu().numpy().astype(np.float32)

            preds_list.append({"boxes": p_boxes, "labels": p_labels, "scores": p_scores})
            tgts_list.append({"boxes": gt_boxes_lb, "labels": gt_labels_np})

            orig_p_boxes = unproject_boxes(p_boxes, meta)
            keep = p_scores >= score_thr
            dets = [
                {
                    "class_id": int(lbl),
                    "damage_type": id_to_name.get(int(lbl), str(lbl)),
                    "confidence": float(sc),
                    "bbox_xyxy": [round(float(x), 1) for x in bx],
                }
                for bx, lbl, sc in zip(
                    orig_p_boxes[keep], p_labels[keep], p_scores[keep], strict=True
                )
            ]
            pred_vc = detections_to_vericlaim_payload(
                dets, image_width=rec.width, image_height=rec.height, mapping=mapping
            )
            gt_dets = [
                {
                    "class_id": int(r.class_id),
                    "damage_type": r.canonical_label,
                    "confidence": 1.0,
                    "bbox_xyxy": list(r.bbox_xyxy),
                }
                for r in rec.regions
            ]
            gt_vc = detections_to_vericlaim_payload(
                gt_dets, image_width=rec.width, image_height=rec.height, mapping=mapping
            )

            gt_has = bool(gt_vc["damage_detected"])
            pred_has = bool(pred_vc["damage_detected"])
            if gt_has and pred_has:
                dmg_tp += 1
            elif not gt_has and pred_has:
                dmg_fp += 1
            elif gt_has and not pred_has:
                dmg_fn += 1
            else:
                dmg_tn += 1

            diff = abs(sev_order[str(pred_vc["severity"])] - sev_order[str(gt_vc["severity"])])
            if diff == 0:
                sev_exact += 1
            if diff <= 1:
                sev_within_one += 1

    det_metrics = compute_voc_map_50(
        preds_list,
        tgts_list,
        class_ids=class_ids,
        id_to_name=id_to_name,
        iou_threshold=0.50,
        score_threshold=score_thr,
    )
    total = max(1, limit)
    p_dmg = dmg_tp / (dmg_tp + dmg_fp) if (dmg_tp + dmg_fp) > 0 else 0.0
    r_dmg = dmg_tp / (dmg_tp + dmg_fn) if (dmg_tp + dmg_fn) > 0 else 0.0
    f1_dmg = 2 * p_dmg * r_dmg / (p_dmg + r_dmg) if (p_dmg + r_dmg) > 0 else 0.0
    fpr_intact = dmg_fp / (dmg_fp + dmg_tn) if (dmg_fp + dmg_tn) > 0 else 0.0

    report = {
        "images_evaluated": limit,
        "detection_metrics": det_metrics,
        "image_triage_metrics": {
            "damage_presence_accuracy": round((dmg_tp + dmg_tn) / total, 4),
            "damage_presence_precision": round(p_dmg, 4),
            "damage_presence_recall": round(r_dmg, 4),
            "damage_presence_f1": round(f1_dmg, 4),
            "clean_car_false_positive_rate": round(fpr_intact, 4),
            "damage_confusion_matrix": {"tp": dmg_tp, "fp": dmg_fp, "fn": dmg_fn, "tn": dmg_tn},
            "severity_exact_accuracy": round(sev_exact / total, 4),
            "severity_within_one_accuracy": round(sev_within_one / total, 4),
        },
        "latency_cpu_ms": {
            "mean": round(float(np.mean(latencies_ms)) if latencies_ms else 0.0, 2),
            "p95": round(float(np.percentile(latencies_ms, 95)) if latencies_ms else 0.0, 2),
        },
    }
    if save_metrics_path is not None:
        save_metrics_path.parent.mkdir(parents=True, exist_ok=True)
        save_metrics_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def save_predictor_visualizations(
    predictor: VeriClaimDamagePredictor,
    records: list[ImageRecord],
    output_dir: Path,
    *,
    num_samples: int = 8,
    score_threshold: float | None = None,
) -> list[Path]:
    """Render Original | GT (Green) | Predicted Boxes + Score (Red) triplets onto disk."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []
    thresh = float(score_threshold if score_threshold is not None else predictor.score_threshold)

    for idx, rec in enumerate(records[:num_samples]):
        payload = predictor.predict_image(rec.image_path, score_threshold=thresh)
        with Image.open(rec.image_path) as im:
            orig_rgb = im.convert("RGB")

        w, h = orig_rgb.size
        gt_panel = orig_rgb.copy()
        gt_draw = ImageDraw.Draw(gt_panel)
        for reg in rec.regions:
            gt_draw.rectangle(reg.bbox_xyxy, outline=(34, 197, 94), width=4)
            gt_draw.text(
                (reg.bbox_xyxy[0] + 4, max(0.0, reg.bbox_xyxy[1] - 14)),
                f"GT:{reg.canonical_label}",
                fill=(34, 197, 94),
            )

        pred_panel = orig_rgb.copy()
        pred_draw = ImageDraw.Draw(pred_panel)
        for det in payload["detections"]:
            bx = det["bbox_xyxy"]
            pred_draw.rectangle(bx, outline=(239, 68, 68), width=4)
            pred_draw.text(
                (bx[0] + 4, bx[1] + 4),
                f"{det['damage_type']} {det['confidence']:.2f}",
                fill=(239, 68, 68),
            )

        strip = Image.new("RGB", (w * 3, h), color=(24, 24, 27))
        strip.paste(orig_rgb, (0, 0))
        strip.paste(gt_panel, (w, 0))
        strip.paste(pred_panel, (w * 2, 0))

        out_file = output_dir / f"compare_{idx:02d}_{rec.filename}"
        strip.save(out_file)
        saved.append(out_file)

    return saved


def save_prediction_visualizations(
    model: Any,
    dataset: VehiDETorchDataset,
    mapping: dict[str, Any],
    output_dir: Path,
    *,
    num_samples: int = 6,
    score_threshold: float = 0.35,
) -> list[Path]:
    """Render TorchVision fallback overlays cleanly for backwards compatibility."""
    import torch  # noqa: PLC0415

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    id_to_name = get_id_to_class_name(mapping)
    saved: list[Path] = []
    model.eval()
    limit = min(len(dataset), num_samples)

    with torch.no_grad():
        for idx in range(limit):
            rec = dataset.records[idx]
            chw, _, _, meta = dataset.get_numpy_sample(idx)
            out = model([torch.from_numpy(chw)])[0]
            p_boxes = unproject_boxes(out["boxes"].detach().cpu().numpy(), meta)
            p_labels = out["labels"].detach().cpu().numpy()
            p_scores = out["scores"].detach().cpu().numpy()

            with Image.open(rec.image_path) as base_img:
                canvas = base_img.convert("RGB")
            draw = ImageDraw.Draw(canvas)
            for reg in rec.regions:
                draw.rectangle(reg.bbox_xyxy, outline=(34, 197, 94), width=3)
            for box, lbl, sc in zip(p_boxes, p_labels, p_scores, strict=True):
                if float(sc) < score_threshold:
                    continue
                cname = id_to_name.get(int(lbl), str(lbl))
                draw.rectangle(box.tolist(), outline=(239, 68, 68), width=3)
                draw.text((box[0] + 4, box[1] + 4), f"{cname} {float(sc):.2f}", fill=(239, 68, 68))

            out_file = output_dir / f"pred_{idx:02d}_{rec.filename}"
            canvas.save(out_file)
            saved.append(out_file)
    return saved
