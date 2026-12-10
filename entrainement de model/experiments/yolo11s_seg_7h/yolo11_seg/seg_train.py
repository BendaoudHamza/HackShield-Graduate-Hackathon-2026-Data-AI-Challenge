"""YOLO11s-seg 7-hour trainer with local SSD training, atomic Drive mirroring & safe resume."""

from __future__ import annotations

import csv
import json
import os
import shutil
import time
from pathlib import Path
from typing import Any

import numpy as np

from yolo11_seg.budget import CumulativeBudgetTracker, atomic_write_json, compute_7h_epoch_budget
from yolo11_seg.seg_dataset import EXPERIMENT_DIR, ensure_parent_workspace_on_path


def atomic_copy_file(src: Path, dst: Path) -> None:
    """Copy a checkpoint atomically so Colab disconnects never leave truncated Drive files."""
    src_p = Path(src)
    if not src_p.exists() or src_p.stat().st_size == 0:
        return
    dst_p = Path(dst)
    dst_p.parent.mkdir(parents=True, exist_ok=True)
    tmp_p = dst_p.with_name(f".{dst_p.name}.tmp")
    shutil.copy2(src_p, tmp_p)
    os.replace(tmp_p, dst_p)


def parse_seg_results_csv(csv_path: Path) -> list[dict[str, Any]]:
    """Parse Ultralytics YOLO-seg results.csv (Box + Mask losses & mAP metrics)."""
    path = Path(csv_path)
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for raw_row in reader:
            cleaned = {str(k).strip(): str(v).strip() for k, v in raw_row.items() if k is not None}
            if not cleaned:
                continue

            def _f(key: str, default: float = 0.0, _r: dict[str, str] = cleaned) -> float:
                try:
                    return float(_r[key])
                except (KeyError, ValueError):
                    return default

            rows.append(
                {
                    "epoch": int(round(_f("epoch", float(len(rows) + 1)))),
                    "epoch_seconds": round(_f("time"), 2),
                    "train_box_loss": round(_f("train/box_loss"), 5),
                    "train_seg_loss": round(_f("train/seg_loss"), 5),
                    "train_cls_loss": round(_f("train/cls_loss"), 5),
                    "train_dfl_loss": round(_f("train/dfl_loss"), 5),
                    "val_box_map50": round(_f("metrics/mAP50(B)"), 4),
                    "val_box_map50_95": round(_f("metrics/mAP50-95(B)"), 4),
                    "val_mask_map50": round(_f("metrics/mAP50(M)"), 4),
                    "val_mask_map50_95": round(_f("metrics/mAP50-95(M)"), 4),
                    "val_mask_precision": round(_f("metrics/precision(M)"), 4),
                    "val_mask_recall": round(_f("metrics/recall(M)"), 4),
                    "lr": round(_f("lr/pg0"), 7),
                }
            )
    return rows


def mirror_run_to_drive_atomic(
    local_run_dir: Path,
    drive_ckpt_dir: Path,
    drive_metrics_dir: Path,
    *,
    epoch: int | None = None,
    save_period: int = 5,
) -> float:
    """Mirror local SSD checkpoints (last.pt, best.pt, results.csv) safely to Google Drive."""
    t0 = time.perf_counter()
    weights_dir = Path(local_run_dir) / "weights"
    last_src = weights_dir / "last.pt"
    best_src = weights_dir / "best.pt"
    csv_src = Path(local_run_dir) / "results.csv"

    # Keep rolling previous last.pt backup before overwriting last.pt on Drive
    drive_last = drive_ckpt_dir / "last.pt"
    if drive_last.exists() and drive_last.stat().st_size > 0:
        atomic_copy_file(drive_last, drive_ckpt_dir / "backups" / "last_prev.pt")

    atomic_copy_file(last_src, drive_last)
    atomic_copy_file(best_src, drive_ckpt_dir / "best.pt")
    atomic_copy_file(csv_src, drive_ckpt_dir / "results.csv")
    atomic_copy_file(csv_src, drive_metrics_dir / "seg_results.csv")
    atomic_copy_file(Path(local_run_dir) / "args.yaml", drive_ckpt_dir / "args.yaml")

    if epoch is not None and save_period > 0 and epoch % save_period == 0:
        atomic_copy_file(last_src, drive_ckpt_dir / "periodic" / f"epoch_{epoch:03d}.pt")

    return round(time.perf_counter() - t0, 2)


def run_pilot_timing_probe(
    data_yaml: Path,
    exp_cfg: dict[str, Any],
    *,
    exp_dir: Path = EXPERIMENT_DIR,
    local_work_root: Path | None = None,
) -> dict[str, Any]:
    """Run a 1-full-epoch T4 GPU + Drive mirror pilot to calculate exact 7h epoch budget."""
    import torch  # noqa: PLC0415
    from ultralytics import YOLO  # noqa: PLC0415

    if not torch.cuda.is_available():
        raise RuntimeError(
            "CUDA GPU is required for the 7-hour YOLO11s-seg pilot run. "
            "Switch Google Colab Runtime -> T4 GPU first."
        )

    budget_cfg = exp_cfg.get("budget", {})
    tr_cfg = exp_cfg.get("training", {})
    model_cfg = exp_cfg.get("model", {})
    seed = int(exp_cfg.get("experiment", {}).get("seed", 42))

    drive_ckpt_dir = (exp_dir / exp_cfg["paths"]["checkpoints_dir"]).resolve()
    drive_metrics_dir = (exp_dir / exp_cfg["paths"]["metrics_dir"]).resolve()
    pilot_local_root = (
        Path(local_work_root) if local_work_root else (drive_ckpt_dir / "_pilot_local")
    ).resolve()
    pilot_local_root.mkdir(parents=True, exist_ok=True)
    drive_metrics_dir.mkdir(parents=True, exist_ok=True)

    pilot_epochs = int(budget_cfg.get("pilot_epochs", 1))
    yolo = YOLO(str(model_cfg.get("pretrained_weights", "yolo11s-seg.pt")))

    t0 = time.perf_counter()
    yolo.train(
        data=str(Path(data_yaml).resolve()),
        epochs=pilot_epochs,
        imgsz=int(exp_cfg["preprocessing"]["image_size"]),
        batch=int(tr_cfg.get("batch_size", 16)),
        device=0,
        seed=seed,
        deterministic=True,
        optimizer=str(tr_cfg.get("optimizer", "AdamW")),
        lr0=float(tr_cfg.get("learning_rate", 0.0015)),
        weight_decay=float(tr_cfg.get("weight_decay", 0.0005)),
        overlap_mask=bool(model_cfg.get("overlap_mask", True)),
        mask_ratio=int(model_cfg.get("mask_ratio", 4)),
        erasing=float(tr_cfg.get("erasing", 0.0)),
        hsv_s=float(tr_cfg.get("hsv_s", 0.30)),
        hsv_v=float(tr_cfg.get("hsv_v", 0.20)),
        mosaic=float(tr_cfg.get("mosaic", 1.0)),
        workers=int(tr_cfg.get("workers", 2)),
        project=str(pilot_local_root),
        name="pilot_probe",
        exist_ok=True,
        plots=False,
        save=True,
    )
    train_val_sec = time.perf_counter() - t0

    # Measure real Drive copy latency for last.pt + best.pt cleanly in _pilot_sync_test
    pilot_run_dir = pilot_local_root / "pilot_probe"
    t_sync0 = time.perf_counter()
    atomic_copy_file(
        pilot_run_dir / "weights" / "last.pt",
        drive_ckpt_dir / "_pilot_sync_probe" / "last.pt",
    )
    atomic_copy_file(
        pilot_run_dir / "weights" / "best.pt",
        drive_ckpt_dir / "_pilot_sync_probe" / "best.pt",
    )
    sync_sec = time.perf_counter() - t_sync0

    per_epoch_sec = (train_val_sec / max(1, pilot_epochs)) + sync_sec
    budget_plan = compute_7h_epoch_budget(
        per_epoch_sec,
        target_gpu_hours=float(budget_cfg.get("target_gpu_hours", 7.0)),
        overhead_reserve_minutes=float(budget_cfg.get("overhead_reserve_minutes", 25.0)),
        close_mosaic_ratio=float(tr_cfg.get("close_mosaic_ratio", 0.20)),
        min_epochs=int(budget_cfg.get("min_epochs", 45)),
        max_epochs=int(budget_cfg.get("max_epochs", 100)),
    )
    budget_plan["gpu_name"] = str(torch.cuda.get_device_name(0))
    budget_plan["pilot_train_val_seconds"] = round(train_val_sec, 2)
    budget_plan["pilot_drive_sync_seconds"] = round(sync_sec, 2)

    out_json = drive_metrics_dir / "pilot_budget.json"
    atomic_write_json(out_json, budget_plan)
    return budget_plan


def run_yolo_seg_experiment(
    data_yaml: Path,
    exp_cfg: dict[str, Any],
    *,
    exp_dir: Path = EXPERIMENT_DIR,
    epochs_override: int | None = None,
    close_mosaic_override: int | None = None,
    resume_from_drive: bool = False,
    local_work_root: Path | None = None,
) -> dict[str, Any]:
    """Run or resume 7h YOLO11s-seg training with local SSD speed & atomic Drive persistence."""
    import torch  # noqa: PLC0415
    from ultralytics import YOLO  # noqa: PLC0415

    hw_cfg = exp_cfg.get("hardware", {})
    if bool(hw_cfg.get("require_gpu_for_full_run", True)) and not torch.cuda.is_available():
        raise RuntimeError(
            "Full 7h segmentation run requires CUDA GPU. Enable Tesla T4 in Colab first."
        )

    ensure_parent_workspace_on_path()
    from src.utils import backup_checkpoint_verified, set_global_seed  # noqa: PLC0415

    seed = int(exp_cfg.get("experiment", {}).get("seed", 42))
    set_global_seed(seed)

    tr_cfg = exp_cfg.get("training", {})
    model_cfg = exp_cfg.get("model", {})
    budget_cfg = exp_cfg.get("budget", {})

    drive_ckpt_dir = (exp_dir / exp_cfg["paths"]["checkpoints_dir"]).resolve()
    drive_metrics_dir = (exp_dir / exp_cfg["paths"]["metrics_dir"]).resolve()
    drive_ckpt_dir.mkdir(parents=True, exist_ok=True)
    drive_metrics_dir.mkdir(parents=True, exist_ok=True)

    pilot_json = drive_metrics_dir / "pilot_budget.json"
    if epochs_override is not None:
        planned_epochs = int(epochs_override)
    elif pilot_json.exists():
        pilot_data = json.loads(pilot_json.read_text(encoding="utf-8"))
        planned_epochs = int(pilot_data["calculated_epochs"])
    else:
        planned_epochs = int(budget_cfg.get("initial_estimated_epochs", 65))

    close_ratio = float(tr_cfg.get("close_mosaic_ratio", 0.2))
    close_mosaic_epochs = (
        int(close_mosaic_override)
        if close_mosaic_override is not None
        else max(8, min(20, int(round(planned_epochs * close_ratio))))
    )

    local_project = (
        Path(local_work_root) if local_work_root else (drive_ckpt_dir / "_local_runs")
    ).resolve()
    local_run_dir = local_project / "yolo11s_seg_run"
    local_weights_dir = local_run_dir / "weights"
    local_weights_dir.mkdir(parents=True, exist_ok=True)

    tracker = CumulativeBudgetTracker(
        drive_metrics_dir / "budget_state.json",
        target_gpu_hours=float(budget_cfg.get("target_gpu_hours", 7.0)),
    )

    drive_last = drive_ckpt_dir / "last.pt"
    drive_best = drive_ckpt_dir / "best.pt"
    drive_csv = drive_ckpt_dir / "results.csv"

    if resume_from_drive:
        backup_last = drive_ckpt_dir / "backups" / "last_prev.pt"
        resume_src = None
        for cand in (drive_last, backup_last):
            if cand.exists() and cand.stat().st_size > 0:
                try:
                    torch.load(str(cand), map_location="cpu", weights_only=False)
                    resume_src = cand
                    break
                except Exception:  # noqa: BLE001
                    continue
        if resume_src is None:
            raise FileNotFoundError(
                f"Cannot resume: no valid last.pt or last_prev.pt in '{drive_ckpt_dir}'."
            )
        atomic_copy_file(resume_src, local_weights_dir / "last.pt")
        if drive_best.exists():
            atomic_copy_file(drive_best, local_weights_dir / "best.pt")
        if drive_csv.exists():
            atomic_copy_file(drive_csv, local_run_dir / "results.csv")
        if (drive_ckpt_dir / "args.yaml").exists():
            atomic_copy_file(drive_ckpt_dir / "args.yaml", local_run_dir / "args.yaml")
        yolo = YOLO(str(local_weights_dir / "last.pt"))
        planned_epochs = tracker.state.get("planned_epochs") or planned_epochs
    else:
        # Preserve any prior checkpoints cleanly before fresh run
        for prev in (drive_best, drive_last):
            if prev.exists() and prev.stat().st_size > 0:
                backup_checkpoint_verified(prev, backup_dir=drive_ckpt_dir / "backups")
        yolo = YOLO(str(model_cfg.get("pretrained_weights", "yolo11s-seg.pt")))

    tracker.start_run(planned_epochs=planned_epochs, resume=resume_from_drive)
    save_period = int(tr_cfg.get("save_period", 5))
    epoch_clock: dict[str, float] = {"t_last": time.perf_counter()}

    def _on_fit_epoch_end(trainer: Any) -> None:
        now = time.perf_counter()
        ep_sec = now - epoch_clock["t_last"]
        epoch_clock["t_last"] = now
        ep_num = int(getattr(trainer, "epoch", 0)) + 1
        metrics = getattr(trainer, "metrics", {}) or {}
        val_box = float(metrics.get("metrics/mAP50(B)", 0.0))
        val_mask = float(metrics.get("metrics/mAP50(M)", 0.0))

        sync_sec = mirror_run_to_drive_atomic(
            Path(trainer.save_dir),
            drive_ckpt_dir,
            drive_metrics_dir,
            epoch=ep_num,
            save_period=save_period,
        )
        tracker.record_epoch(
            epoch=ep_num,
            epoch_seconds=ep_sec,
            val_box_map50=val_box,
            val_mask_map50=val_mask,
        )
        print(
            f"[Drive Sync] Epoch {ep_num}/{planned_epochs} | "
            f"cumulative={tracker.cumulative_hours:.2f}h / {tracker.target_gpu_hours:.1f}h | "
            f"val Box/Mask mAP@50={val_box:.4f}/{val_mask:.4f} | sync={sync_sec:.1f}s"
        )

    yolo.add_callback("on_fit_epoch_end", _on_fit_epoch_end)

    if resume_from_drive:
        yolo.train(resume=True)
    else:
        yolo.train(
            data=str(Path(data_yaml).resolve()),
            epochs=planned_epochs,
            imgsz=int(exp_cfg["preprocessing"]["image_size"]),
            batch=int(tr_cfg.get("batch_size", 16)),
            device=0,
            seed=seed,
            deterministic=True,
            optimizer=str(tr_cfg.get("optimizer", "AdamW")),
            lr0=float(tr_cfg.get("learning_rate", 0.0015)),
            lrf=float(tr_cfg.get("lrf", 0.01)),
            weight_decay=float(tr_cfg.get("weight_decay", 0.0005)),
            warmup_epochs=float(tr_cfg.get("warmup_epochs", 3.0)),
            cos_lr=bool(tr_cfg.get("cos_lr", True)),
            patience=int(tr_cfg.get("early_stopping_patience", 0)),
            close_mosaic=close_mosaic_epochs,
            mosaic=float(tr_cfg.get("mosaic", 1.0)),
            erasing=float(tr_cfg.get("erasing", 0.0)),
            hsv_h=float(tr_cfg.get("hsv_h", 0.015)),
            hsv_s=float(tr_cfg.get("hsv_s", 0.30)),
            hsv_v=float(tr_cfg.get("hsv_v", 0.20)),
            fliplr=float(tr_cfg.get("fliplr", 0.5)),
            scale=float(tr_cfg.get("scale", 0.5)),
            overlap_mask=bool(model_cfg.get("overlap_mask", True)),
            mask_ratio=int(model_cfg.get("mask_ratio", 4)),
            workers=int(tr_cfg.get("workers", 2)),
            save=True,
            save_period=save_period,
            val=True,
            plots=True,
            project=str(local_project),
            name="yolo11s_seg_run",
            exist_ok=True,
        )

    # Final sync & parse complete history
    mirror_run_to_drive_atomic(local_run_dir, drive_ckpt_dir, drive_metrics_dir, save_period=0)
    history = parse_seg_results_csv(drive_ckpt_dir / "results.csv")
    atomic_write_json(drive_metrics_dir / "seg_train_history.json", {"history": history})

    return {
        "planned_epochs": planned_epochs,
        "cumulative_gpu_hours": tracker.cumulative_hours,
        "best_checkpoint": str(drive_best),
        "last_checkpoint": str(drive_last),
        "history": history,
    }


def export_yolo_seg_onnx_bundle(
    weights_path: Path,
    exp_cfg: dict[str, Any],
    mapping: dict[str, Any],
    export_dir: Path,
    *,
    metrics_summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Export trained YOLO11s-seg weights cleanly to ONNX & verify dual CPU outputs."""
    from datetime import UTC, datetime  # noqa: PLC0415

    import onnx  # noqa: PLC0415
    import onnxruntime as ort  # noqa: PLC0415
    from ultralytics import YOLO  # noqa: PLC0415

    ensure_parent_workspace_on_path()
    from src.utils import (  # noqa: PLC0415
        backup_checkpoint_verified,
        file_sha256,
        get_id_to_class_name,
        get_yolo_to_vericlaim_id,
    )

    src_w = Path(weights_path).resolve()
    if not src_w.exists():
        raise FileNotFoundError(f"Segmentation checkpoint not found: '{src_w}'")

    out_dir = Path(export_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    dst_w = out_dir / "model_weights.pt"
    dst_onnx = out_dir / "model.onnx"
    for prev in (dst_w, dst_onnx):
        if prev.exists() and prev.stat().st_size > 0:
            backup_checkpoint_verified(prev, backup_dir=out_dir / "backups")

    shutil.copy2(src_w, dst_w)
    image_size = int(exp_cfg["preprocessing"]["image_size"])
    export_cfg = exp_cfg.get("export", {})
    model_cfg = exp_cfg.get("model", {})

    yolo = YOLO(str(dst_w))
    exported_raw = Path(
        str(
            yolo.export(
                format="onnx",
                imgsz=image_size,
                opset=int(export_cfg.get("opset_version", 17)),
                simplify=bool(export_cfg.get("onnx_simplify", True)),
                nms=bool(export_cfg.get("onnx_nms", False)),
                dynamic=bool(export_cfg.get("dynamic", False)),
            )
        )
    ).resolve()
    if exported_raw != dst_onnx:
        shutil.move(str(exported_raw), str(dst_onnx))

    onnx.checker.check_model(onnx.load(str(dst_onnx)))
    sess = ort.InferenceSession(str(dst_onnx), providers=["CPUExecutionProvider"])
    in_name = sess.get_inputs()[0].name
    outputs = sess.run(None, {in_name: np.zeros((1, 3, image_size, image_size), dtype=np.float32)})
    out_shapes = [list(np.asarray(o).shape) for o in outputs]
    if len(outputs) < 2:
        raise RuntimeError(
            f"Expected dual YOLO-seg outputs (output0 det+coeff, output1 protos); got {out_shapes}"
        )

    yolo_to_vc = get_yolo_to_vericlaim_id(mapping)
    class_map_path = out_dir / "class_mapping.json"
    class_map_path.write_text(json.dumps(mapping, indent=2), encoding="utf-8")

    pre_payload = {
        "model_family": "yolo11-seg",
        "architecture": str(model_cfg.get("architecture", "yolo11s-seg")),
        "image_size": image_size,
        "mask_ratio": int(model_cfg.get("mask_ratio", 4)),
        "num_mask_coeffs": int(model_cfg.get("num_mask_coeffs", 32)),
        "keep_aspect_ratio": True,
        "pad_value": 114,
        "normalize_mean": [0.0, 0.0, 0.0],
        "normalize_std": [1.0, 1.0, 1.0],
        "score_threshold": float(model_cfg.get("score_threshold", 0.25)),
        "eval_raw_score_threshold": float(model_cfg.get("eval_raw_score_threshold", 0.01)),
        "nms_iou_threshold": float(model_cfg.get("nms_iou_threshold", 0.45)),
        "max_detections_per_image": int(model_cfg.get("max_detections_per_image", 50)),
        "yolo_to_vericlaim_id": {str(k): int(v) for k, v in sorted(yolo_to_vc.items())},
        "id_to_class": {str(k): str(v) for k, v in get_id_to_class_name(mapping).items()},
    }
    pre_path = out_dir / "preprocessing_config.json"
    pre_path.write_text(json.dumps(pre_payload, indent=2), encoding="utf-8")

    manifest = {
        "exported_at": datetime.now(UTC).isoformat(),
        "model_family": "yolo11-seg",
        "architecture": str(model_cfg.get("architecture", "yolo11s-seg")),
        "input_size": image_size,
        "license": str(exp_cfg.get("experiment", {}).get("license", "GNU AGPL-3.0")),
        "onnx_verification": {
            "provider": "CPUExecutionProvider",
            "input_name": in_name,
            "output_shapes": out_shapes,
        },
        "artifacts": {
            "weights_pt": dst_w.name,
            "weights_sha256": file_sha256(dst_w),
            "onnx": dst_onnx.name,
            "onnx_sha256": file_sha256(dst_onnx),
            "class_mapping_json": class_map_path.name,
            "preprocessing_config_json": pre_path.name,
        },
        "metrics_summary": metrics_summary or {},
    }
    (out_dir / "model_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest
