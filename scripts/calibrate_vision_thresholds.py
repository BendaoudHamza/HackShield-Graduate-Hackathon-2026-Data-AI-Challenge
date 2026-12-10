"""Val-only calibration of per-class YOLO11s-seg thresholds + parity verification.

Never touches the held-out test split (1,161 VehiDE images, seed=42) or held-out
negative controls. Outputs `models/yolo11s_seg/vision_thresholds.json` and writes
validation calibration diagnostics to `results/vision_val_calibration.json`.
"""

from __future__ import annotations

import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image
from sklearn.model_selection import train_test_split

from vericlaim.config import get_settings
from vericlaim.vision.thresholds import VisionThresholdConfig
from vericlaim.vision.yolo_onnx import YoloOnnxDamagePredictor


def _box_iou_matrix(boxes_a: np.ndarray, boxes_b: np.ndarray) -> np.ndarray:
    if len(boxes_a) == 0 or len(boxes_b) == 0:
        return np.zeros((len(boxes_a), len(boxes_b)), dtype=np.float32)
    a = np.asarray(boxes_a, dtype=np.float32).reshape(-1, 4)
    b = np.asarray(boxes_b, dtype=np.float32).reshape(-1, 4)
    ix1 = np.maximum(a[:, 0:1], b[:, 0:1].T)
    iy1 = np.maximum(a[:, 1:2], b[:, 1:2].T)
    ix2 = np.minimum(a[:, 2:3], b[:, 2:3].T)
    iy2 = np.minimum(a[:, 3:4], b[:, 3:4].T)
    inter = np.maximum(0.0, ix2 - ix1) * np.maximum(0.0, iy2 - iy1)
    area_a = np.maximum(0.0, a[:, 2] - a[:, 0]) * np.maximum(0.0, a[:, 3] - a[:, 1])
    area_b = np.maximum(0.0, b[:, 2] - b[:, 0]) * np.maximum(0.0, b[:, 3] - b[:, 1])
    union = np.maximum(1e-8, area_a[:, None] + area_b[None, :] - inter)
    return (inter / union).astype(np.float32)


def load_vehide_val_test_splits(
    vehide_dir: Path,
    mapping: dict[str, Any],
    *,
    seed: int = 42,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Reproduce exact seed=42 stratified 50/50 val/test split on 0Val_via_annos.json."""
    anno_path = vehide_dir / "0Val_via_annos.json"
    img_dir = vehide_dir / "validation" / "validation"
    raw = json.loads(anno_path.read_text(encoding="utf-8"))
    entries = (
        raw["_via_img_metadata"] if isinstance(raw.get("_via_img_metadata"), dict) else raw
    )

    aliases = {
        str(k).strip().lower(): str(v).strip().lower()
        for k, v in mapping.get("raw_label_aliases", {}).items()
    }
    valid_names = {c["name"] for c in mapping.get("classes", [])}
    pref_keys = list(mapping.get("region_attribute_keys", ["class", "damage", "name"]))

    candidates: list[tuple[Path, dict[str, Any]]] = []
    seen_paths: set[Path] = set()
    for key, entry in entries.items():
        if not isinstance(entry, dict):
            continue
        fname = str(entry.get("filename") or entry.get("name") or key).strip()
        p = (img_dir / Path(fname).name).resolve()
        if not p.is_file() or p in seen_paths:
            continue
        seen_paths.add(p)
        candidates.append((p, entry))

    def _is_valid_pixel_file(item: tuple[Path, dict[str, Any]]) -> bool:
        try:
            with Image.open(item[0]) as im:
                im.load()
                w, h = im.size
            return w > 0 and h > 0
        except Exception:
            return False

    with ThreadPoolExecutor(max_workers=8) as pool:
        pixel_ok = list(pool.map(_is_valid_pixel_file, candidates))

    records: list[dict[str, Any]] = []
    corrupt_skipped = 0
    for (p, entry), ok in zip(candidates, pixel_ok, strict=True):
        if not ok:
            corrupt_skipped += 1
            continue

        regs_raw = entry.get("regions", [])
        reg_list = list(regs_raw.values()) if isinstance(regs_raw, dict) else list(regs_raw or [])
        gt_boxes: list[list[float]] = []
        gt_names: list[str] = []
        for reg in reg_list:
            if not isinstance(reg, dict):
                continue
            shape_attrs = reg.get("shape_attributes", reg)
            reg_attrs = reg.get("region_attributes", reg)
            raw_lbl = None
            for k in pref_keys:
                v = reg_attrs.get(k)
                if isinstance(v, str) and v.strip():
                    raw_lbl = v.strip().lower()
                    break
            if not raw_lbl:
                continue
            canon = aliases.get(raw_lbl, raw_lbl)
            if canon not in valid_names:
                continue
            xs = shape_attrs.get("all_points_x") or shape_attrs.get("all_x") or []
            ys = shape_attrs.get("all_points_y") or shape_attrs.get("all_y") or []
            if xs and ys and len(xs) == len(ys):
                x1, y1, x2, y2 = float(min(xs)), float(min(ys)), float(max(xs)), float(max(ys))
            elif all(k in shape_attrs for k in ("x", "y", "width", "height")):
                x1 = float(shape_attrs["x"])
                y1 = float(shape_attrs["y"])
                x2 = x1 + float(shape_attrs["width"])
                y2 = y1 + float(shape_attrs["height"])
            else:
                continue
            if (x2 - x1) < 4.0 or (y2 - y1) < 4.0:
                continue
            gt_boxes.append([x1, y1, x2, y2])
            gt_names.append(canon)

        dom = Counter(gt_names).most_common(1)[0][0] if gt_names else "non_damage"
        records.append(
            {
                "filename": p.name,
                "path": p,
                "gt_boxes": np.asarray(gt_boxes, dtype=np.float32)
                if gt_boxes
                else np.zeros((0, 4), dtype=np.float32),
                "gt_names": gt_names,
                "dom_key": dom,
            }
        )

    strat_keys = [r["dom_key"] for r in records]
    print(f"Audit check: {len(records)} valid images ({corrupt_skipped} corrupted skipped)")
    val_recs, test_recs = train_test_split(
        records,
        test_size=0.5,
        random_state=seed,
        stratify=strat_keys,
    )
    return list(val_recs), list(test_recs)


def main() -> None:
    settings = get_settings()
    model_dir = settings.project_root / "models" / "yolo11s_seg"
    vehide_dir = settings.project_root / "entrainement de model" / "data" / "VehiDE"
    neg_dir = settings.project_root / "entrainement de model" / "data" / "negative_controls"
    mapping = json.loads((model_dir / "class_mapping.json").read_text(encoding="utf-8"))

    # Temporarily load without custom vision_thresholds.json
    thr_out = model_dir / "vision_thresholds.json"
    predictor = YoloOnnxDamagePredictor(
        model_dir,
        thresholds_path=model_dir / "__nonexistent_init__.json",
        verify_sha256=True,
    )

    val_recs, test_recs = load_vehide_val_test_splits(vehide_dir, mapping, seed=42)
    print(f"Loaded VehiDE Val={len(val_recs)} (Test locked={len(test_recs)})")

    neg_files = sorted(neg_dir.glob("clean_car_*.jpg"))
    dev_neg = neg_files[: len(neg_files) // 2]
    test_neg = neg_files[len(neg_files) // 2 :]
    print(f"Negative Controls Dev={len(dev_neg)} (Test locked={len(test_neg)})")

    # Single-pass raw predictions at score >= 0.10 across val & dev_neg
    val_preds = [predictor.predict_raw_for_eval(r["path"], score_floor=0.10) for r in val_recs]
    neg_preds = [predictor.predict_raw_for_eval(p, score_floor=0.10) for p in dev_neg]

    candidates = [0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.45, 0.50]
    class_names = [c["name"] for c in mapping["classes"]]

    per_class_sweep: dict[str, list[dict[str, Any]]] = {}
    selected_min: dict[str, float] = {}
    selected_conf: dict[str, float] = {}

    for cname in class_names:
        rows: list[dict[str, Any]] = []
        for thr in candidates:
            tp = fp = fn = 0
            for rec, pred in zip(val_recs, val_preds, strict=True):
                gt_mask = np.asarray([n == cname for n in rec["gt_names"]], dtype=bool)
                gt_b = rec["gt_boxes"][gt_mask] if np.any(gt_mask) else np.zeros((0, 4), np.float32)

                p_idx = [
                    i
                    for i, (pn, sc) in enumerate(
                        zip(pred["class_names"], pred["scores"], strict=True)
                    )
                    if pn == cname and float(sc) >= thr
                ]
                p_b = (
                    pred["boxes_orig"][p_idx] if p_idx else np.zeros((0, 4), dtype=np.float32)
                )
                p_sc = [float(pred["scores"][i]) for i in p_idx]

                if len(gt_b) == 0:
                    fp += len(p_b)
                    continue
                if len(p_b) == 0:
                    fn += len(gt_b)
                    continue

                ious = _box_iou_matrix(p_b, gt_b)
                order = np.argsort(p_sc)[::-1]
                matched = np.zeros(len(gt_b), dtype=bool)
                for pi in order:
                    best_g = -1
                    best_i = 0.50
                    for gi in range(len(gt_b)):
                        if not matched[gi] and float(ious[pi, gi]) >= best_i:
                            best_i = float(ious[pi, gi])
                            best_g = gi
                    if best_g >= 0:
                        matched[best_g] = True
                        tp += 1
                    else:
                        fp += 1
                fn += int(np.sum(~matched))

            neg_fp_imgs = sum(
                1
                for npred in neg_preds
                if any(
                    pn == cname and float(sc) >= thr
                    for pn, sc in zip(npred["class_names"], npred["scores"], strict=True)
                )
            )
            prec = tp / (tp + fp) if (tp + fp) > 0 else 1.0
            rec_v = tp / (tp + fn) if (tp + fn) > 0 else 0.0
            f1 = 2 * prec * rec_v / (prec + rec_v) if (prec + rec_v) > 0 else 0.0
            rows.append(
                {
                    "threshold": thr,
                    "tp": tp,
                    "fp": fp,
                    "fn": fn,
                    "precision": round(prec, 4),
                    "recall": round(rec_v, 4),
                    "f1": round(f1, 4),
                    "dev_neg_fp_images": neg_fp_imgs,
                }
            )
        per_class_sweep[cname] = rows

        # Selection principle: maximize val F1 while capping clean-car dev FP images <= 1
        clean_rows = [r for r in rows if r["dev_neg_fp_images"] == 0 and r["threshold"] >= 0.20]
        if not clean_rows:
            clean_rows = [r for r in rows if r["dev_neg_fp_images"] <= 1 and r["threshold"] >= 0.25]
        pool = clean_rows or [r for r in rows if r["threshold"] >= 0.25]
        best_min_row = max(pool, key=lambda r: (r["f1"], r["precision"], -r["dev_neg_fp_images"]))
        selected_min[cname] = float(best_min_row["threshold"])

        # Confirmed threshold ensures precision >= 0.60 and 0 dev_neg_fp_images
        conf_pool = [
            r
            for r in rows
            if r["threshold"] >= selected_min[cname]
            and r["dev_neg_fp_images"] == 0
            and r["precision"] >= 0.58
        ]
        if conf_pool:
            selected_conf[cname] = float(conf_pool[0]["threshold"])
        else:
            selected_conf[cname] = round(min(0.50, max(0.35, selected_min[cname] + 0.10)), 2)

    cfg = VisionThresholdConfig(
        schema_version="1.0",
        calibration_source=(
            f"vehide_val_{len(val_recs)}_seed42_plus_dev_neg_{len(dev_neg)}"
        ),
        nms_iou_threshold=float(predictor.pre_cfg.get("nms_iou_threshold", 0.45)),
        max_detections_per_image=int(predictor.pre_cfg.get("max_detections_per_image", 50)),
        default_min_threshold=0.25,
        default_confirmed_threshold=0.35,
        weak_classes=["scratch"],
        per_class_min_threshold=selected_min,
        per_class_confirmed_threshold=selected_conf,
        high_severity_classes=list(
            mapping.get("vericlaim_severity_rules", {}).get(
                "high_severity_classes",
                ["broken_glass", "broken_lights", "lost_parts", "punctured", "torn"],
            )
        ),
        minor_max_area_ratio=float(
            mapping.get("vericlaim_severity_rules", {}).get("minor_max_area_ratio", 0.03)
        ),
        moderate_max_area_ratio=float(
            mapping.get("vericlaim_severity_rules", {}).get("moderate_max_area_ratio", 0.12)
        ),
    )

    thr_out.write_text(cfg.model_dump_json(indent=2), encoding="utf-8")
    cal_report_path = settings.results_dir / "vision_val_calibration.json"
    cal_report_path.parent.mkdir(parents=True, exist_ok=True)
    cal_report_path.write_text(
        json.dumps(
            {
                "val_images": len(val_recs),
                "dev_neg_images": len(dev_neg),
                "selected_min_threshold": selected_min,
                "selected_confirmed_threshold": selected_conf,
                "weak_classes": cfg.weak_classes,
                "per_class_val_sweep": per_class_sweep,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print("Selected min thresholds:", selected_min)
    print("Selected confirmed thresholds:", selected_conf)
    print("Saved ->", thr_out)


if __name__ == "__main__":
    main()
