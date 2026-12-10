"""Dual-mode (Colab GPU recommended / CPU fallback) training pipeline with verified backups."""

from __future__ import annotations

import contextlib
import csv
import json
import shutil
import time
from pathlib import Path
from typing import Any

from tqdm import tqdm

from src.dataset import ImageRecord, VehiDETorchDataset, detection_collate_fn, export_yolo_dataset
from src.evaluate import evaluate_detector
from src.model import (
    build_yolo_model,
    load_checkpoint,
    save_checkpoint,
    set_backbone_trainable,
)
from src.utils import (
    backup_checkpoint_verified,
    configure_cpu_environment,
    detect_runtime_hardware,
    ensure_output_dirs,
    preserve_existing_checkpoints,
    resolve_training_profile,
    set_global_seed,
)


def _require_torch() -> Any:
    import torch  # noqa: PLC0415

    return torch


def parse_ultralytics_results_csv(csv_path: Path) -> list[dict[str, Any]]:
    """Parse Ultralytics results.csv into a clean normalized list of per-epoch telemetry dicts."""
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

            def _f(key: str, default: float = 0.0, _row: dict[str, str] = cleaned) -> float:
                try:
                    return float(_row[key])
                except (KeyError, ValueError):
                    return default

            epoch_num = int(round(_f("epoch", float(len(rows) + 1))))
            box_loss = _f("train/box_loss")
            cls_loss = _f("train/cls_loss")
            dfl_loss = _f("train/dfl_loss")
            rows.append(
                {
                    "epoch": epoch_num,
                    "train_loss": round(box_loss + cls_loss + dfl_loss, 5),
                    "train_box_loss": round(box_loss, 5),
                    "train_cls_loss": round(cls_loss, 5),
                    "train_dfl_loss": round(dfl_loss, 5),
                    "val_box_loss": round(_f("val/box_loss"), 5),
                    "val_cls_loss": round(_f("val/cls_loss"), 5),
                    "val_dfl_loss": round(_f("val/dfl_loss"), 5),
                    "val_map_50": round(_f("metrics/mAP50(B)"), 4),
                    "val_map_50_95": round(_f("metrics/mAP50-95(B)"), 4),
                    "val_precision": round(_f("metrics/precision(B)"), 4),
                    "val_recall": round(_f("metrics/recall(B)"), 4),
                    "lr": round(_f("lr/pg0"), 7),
                }
            )
    return rows


def benchmark_yolo_throughput(
    architecture: str,
    probe_splits: dict[str, list[ImageRecord]],
    mapping: dict[str, Any],
    *,
    imgsz: int,
    batch_size: int,
    device: str,
    work_dir: Path,
) -> dict[str, Any]:
    """Measure real 1-epoch mini-batch speed on active hardware without inventing estimates."""
    work_root = Path(work_dir).resolve()
    probe_ds_dir = work_root / "_throughput_data"
    data_yaml = export_yolo_dataset(
        probe_splits,
        mapping,
        probe_ds_dir,
        copy_images=True,
    )
    yolo = build_yolo_model(architecture)
    t0 = time.perf_counter()
    yolo.train(
        data=str(data_yaml),
        epochs=1,
        imgsz=int(imgsz),
        batch=min(int(batch_size), max(1, len(probe_splits.get("train", [])))),
        device=device,
        project=str(work_root),
        name="probe_run",
        exist_ok=True,
        plots=False,
        save=False,
        val=False,
        verbose=False,
        workers=0,
    )
    elapsed = time.perf_counter() - t0
    num_imgs = max(1, len(probe_splits.get("train", [])))
    num_batches = max(1, (num_imgs + batch_size - 1) // batch_size)
    return {
        "device": device,
        "architecture": architecture,
        "image_size": imgsz,
        "probe_images": num_imgs,
        "elapsed_seconds": round(elapsed, 2),
        "sec_per_image": round(elapsed / num_imgs, 4),
        "sec_per_batch": round(elapsed / num_batches, 3),
    }


def run_yolo_training_pipeline(
    data_yaml: Path,
    cfg: dict[str, Any],
    *,
    workspace_root: Path | None = None,
    architecture_override: str | None = None,
    imgsz_override: int | None = None,
    batch_override: int | None = None,
    epochs_override: int | None = None,
    resume_checkpoint: Path | None = None,
    smoke_only: bool = False,
) -> dict[str, Any]:
    """Train YOLO11s (GPU) or YOLO11n (CPU fallback) cleanly with verified checkpoint backups."""
    proj_cfg = cfg.get("project", {})
    hw_cfg = cfg.get("hardware", {})
    tr_cfg = cfg.get("training", {})
    seed = int(proj_cfg.get("seed", 42))

    set_global_seed(seed)
    out_dirs = ensure_output_dirs(cfg, workspace_root=workspace_root)
    ckpt_root = out_dirs["checkpoints_dir"]

    # Always verify and preserve any existing checkpoints (including v1.0 best_checkpoint.pt)
    preserved_backups = preserve_existing_checkpoints(ckpt_root)

    hardware = detect_runtime_hardware(
        preferred=str(hw_cfg.get("device", "auto")),
        num_threads=int(hw_cfg.get("num_threads", 2)),
    )
    profile = resolve_training_profile(cfg, hardware=hardware)

    arch = str(architecture_override or profile["architecture"])
    imgsz = int(imgsz_override or profile["image_size"])
    batch = int(batch_override or profile["batch_size"])
    epochs = int(epochs_override or profile["epochs"])
    device = str(profile["device"])

    if smoke_only:
        run_project = ckpt_root / "_smoke_test"
        run_name = "smoke_run"
        epochs = int(epochs_override or 1)
        batch = min(batch, 4)
        save_period = -1
        patience = 0
        workers = 0
    else:
        run_project = ckpt_root
        run_name = "yolo11_run"
        save_period = int(tr_cfg.get("save_period", 1))
        patience = int(tr_cfg.get("early_stopping_patience", 6))
        workers = int(tr_cfg.get("num_workers", 2))

    resume_mode = False
    if resume_checkpoint is not None and Path(resume_checkpoint).exists():
        yolo = build_yolo_model(arch, weights_path=Path(resume_checkpoint))
        resume_mode = True
    else:
        yolo = build_yolo_model(arch)

    train_kwargs: dict[str, Any] = {
        "data": str(Path(data_yaml).resolve()),
        "epochs": epochs,
        "imgsz": imgsz,
        "batch": batch,
        "device": device,
        "seed": seed,
        "deterministic": True,
        "optimizer": str(tr_cfg.get("optimizer", "AdamW")),
        "lr0": float(tr_cfg.get("learning_rate", 0.0015)),
        "weight_decay": float(tr_cfg.get("weight_decay", 0.0005)),
        "warmup_epochs": float(tr_cfg.get("warmup_epochs", 3.0)),
        "cos_lr": True,
        "patience": patience,
        "close_mosaic": int(tr_cfg.get("close_mosaic", 10)),
        "mosaic": 0.0 if smoke_only else float(tr_cfg.get("mosaic", 1.0)),
        "fliplr": float(tr_cfg.get("fliplr", 0.5)),
        "hsv_h": float(tr_cfg.get("hsv_h", 0.015)),
        "hsv_s": float(tr_cfg.get("hsv_s", 0.5)),
        "hsv_v": float(tr_cfg.get("hsv_v", 0.35)),
        "scale": float(tr_cfg.get("scale", 0.5)),
        "workers": workers,
        "save": True,
        "save_period": save_period,
        "val": not smoke_only,
        "plots": not smoke_only,
        "project": str(run_project),
        "name": run_name,
        "exist_ok": True,
        "resume": resume_mode,
    }
    if device == "cpu":
        train_kwargs["amp"] = False

    t0 = time.perf_counter()
    yolo.train(**train_kwargs)
    elapsed_sec = round(time.perf_counter() - t0, 2)

    run_dir = run_project / run_name
    weights_dir = run_dir / "weights"
    raw_best = weights_dir / "best.pt"
    raw_last = weights_dir / "last.pt"
    chosen_best = raw_best if raw_best.exists() else raw_last

    history = parse_ultralytics_results_csv(run_dir / "results.csv")
    best_map50 = max((h["val_map_50"] for h in history), default=0.0)

    if smoke_only:
        return {
            "smoke_only": True,
            "mode": profile["mode"],
            "device": device,
            "architecture": arch,
            "image_size": imgsz,
            "elapsed_seconds": elapsed_sec,
            "smoke_run_dir": str(run_dir),
            "smoke_checkpoint": str(chosen_best) if chosen_best.exists() else None,
            "preserved_backups": preserved_backups,
            "history": history,
        }

    stable_best = ckpt_root / "yolo11_best.pt"
    if stable_best.exists() and stable_best.stat().st_size > 0:
        backup_checkpoint_verified(stable_best, backup_dir=ckpt_root / "backups")
    if chosen_best.exists():
        shutil.copy2(chosen_best, stable_best)

    history_path = out_dirs["metrics_dir"] / "train_history.json"
    history_path.write_text(json.dumps(history, indent=2), encoding="utf-8")

    return {
        "smoke_only": False,
        "mode": profile["mode"],
        "device": device,
        "architecture": arch,
        "image_size": imgsz,
        "elapsed_seconds": elapsed_sec,
        "best_val_map_50": best_map50,
        "best_checkpoint": str(stable_best),
        "raw_best_checkpoint": str(raw_best) if raw_best.exists() else None,
        "last_checkpoint": str(raw_last) if raw_last.exists() else None,
        "history_path": str(history_path),
        "preserved_backups": preserved_backups,
        "history": history,
    }


def train_one_epoch(
    model: Any,
    dataloader: Any,
    optimizer: Any,
    *,
    epoch: int,
    grad_clip_norm: float = 5.0,
    max_batches: int | None = None,
    keep_backbone_bn_frozen: bool = False,
) -> dict[str, float]:
    """Run one TorchVision fallback CPU epoch safely without frozen-BN stats drift."""
    torch = _require_torch()
    device = torch.device("cpu")
    model.train()
    if keep_backbone_bn_frozen and hasattr(model, "backbone"):
        model.backbone.eval()

    total_loss = 0.0
    cls_loss_sum = 0.0
    reg_loss_sum = 0.0
    steps = 0
    t0 = time.perf_counter()

    iterator = tqdm(dataloader, desc=f"Epoch {epoch} [TorchVision CPU]", leave=False)
    for step_idx, (images, targets) in enumerate(iterator):
        if max_batches is not None and step_idx >= max_batches:
            break
        cpu_images = [img.to(device) for img in images]
        cpu_targets = [{k: v.to(device) for k, v in t.items()} for t in targets]

        optimizer.zero_grad(set_to_none=True)
        loss_dict = model(cpu_images, cpu_targets)
        losses = sum(loss for loss in loss_dict.values())
        if not torch.isfinite(losses):
            raise FloatingPointError(
                f"Non-finite training loss encountered at epoch {epoch}: {losses}"
            )

        losses.backward()
        if grad_clip_norm > 0:
            torch.nn.utils.clip_grad_norm_(model.parameters(), grad_clip_norm)
        optimizer.step()

        step_loss = float(losses.detach().item())
        total_loss += step_loss
        cls_val = float(
            sum(
                v.detach().item()
                for k, v in loss_dict.items()
                if "cls" in k or "classification" in k
            )
        )
        reg_val = float(
            sum(
                v.detach().item()
                for k, v in loss_dict.items()
                if "bbox" in k or "reg" in k or "box" in k
            )
        )
        cls_loss_sum += cls_val
        reg_loss_sum += reg_val
        steps += 1
        iterator.set_postfix(loss=f"{step_loss:.4f}")

    elapsed = time.perf_counter() - t0
    denom = max(1, steps)
    return {
        "steps": float(steps),
        "train_loss": round(total_loss / denom, 5),
        "cls_loss": round(cls_loss_sum / denom, 5),
        "reg_loss": round(reg_loss_sum / denom, 5),
        "epoch_seconds": round(elapsed, 2),
        "sec_per_batch": round(elapsed / denom, 3),
    }


def benchmark_batch_throughput(
    model: Any,
    train_dataset: VehiDETorchDataset,
    batch_size: int = 8,
    *,
    num_batches: int = 2,
) -> dict[str, float]:
    """Measure real TorchVision CPU seconds/batch without inventing estimates."""
    torch = _require_torch()
    from torch.utils.data import DataLoader  # noqa: PLC0415

    loader = DataLoader(
        train_dataset,
        batch_size=min(batch_size, max(1, len(train_dataset))),
        shuffle=False,
        num_workers=0,
        collate_fn=detection_collate_fn,
    )
    optimizer = torch.optim.SGD([p for p in model.parameters() if p.requires_grad], lr=1e-4)
    return train_one_epoch(model, loader, optimizer, epoch=0, max_batches=num_batches)


def run_training_pipeline(
    model: Any,
    splits: dict[str, list[Any]],
    cfg: dict[str, Any],
    mapping: dict[str, Any],
    *,
    workspace_root: Path | None = None,
    resume_checkpoint: Path | None = None,
    max_train_batches: int | None = None,
    epochs_override: int | None = None,
    smoke_only: bool = False,
) -> dict[str, Any]:
    """Fixed TorchVision CPU fallback loop (isolated smoke dir, BN freeze, proper resume)."""
    torch = _require_torch()
    from torch.utils.data import DataLoader  # noqa: PLC0415

    proj_cfg = cfg.get("project", {})
    pre_cfg = dict(cfg.get("preprocessing", {}))
    tr_cfg = cfg.get("training", {})
    seed = int(proj_cfg.get("seed", 42))

    # SSDLite TorchVision expects [0, 1] raw scale before internal image_mean=0.5/std=0.5
    pre_cfg["normalize_mean"] = [0.0, 0.0, 0.0]
    pre_cfg["normalize_std"] = [1.0, 1.0, 1.0]

    configure_cpu_environment(int(cfg.get("hardware", {}).get("num_threads", 2)))
    set_global_seed(seed)
    out_dirs = ensure_output_dirs(cfg, workspace_root=workspace_root)
    ckpt_dir = (
        (out_dirs["checkpoints_dir"] / "_smoke_test")
        if smoke_only
        else out_dirs["checkpoints_dir"]
    )
    ckpt_dir.mkdir(parents=True, exist_ok=True)
    if not smoke_only:
        preserve_existing_checkpoints(ckpt_dir)

    batch_size = int(tr_cfg.get("cpu_fallback_batch_size", 8))
    epochs = int(
        epochs_override if epochs_override is not None else tr_cfg.get("cpu_fallback_epochs", 8)
    )
    lr = float(tr_cfg.get("learning_rate", 8e-4))
    weight_decay = float(tr_cfg.get("weight_decay", 5e-4))
    freeze_epochs = int(tr_cfg.get("freeze_backbone_epochs", 2))
    grad_clip = float(tr_cfg.get("grad_clip_norm", 5.0))
    patience = int(tr_cfg.get("early_stopping_patience", 4))
    num_workers = 0 if smoke_only else int(tr_cfg.get("num_workers", 2))

    train_ds = VehiDETorchDataset(splits["train"], pre_cfg, is_train=True, seed=seed)
    val_ds = VehiDETorchDataset(splits["val"], pre_cfg, is_train=False, seed=seed + 10)
    if len(train_ds) == 0:
        raise ValueError("Training split is empty.")

    train_loader = DataLoader(
        train_ds,
        batch_size=min(batch_size, len(train_ds)),
        shuffle=True,
        num_workers=num_workers,
        collate_fn=detection_collate_fn,
    )
    val_loader = (
        DataLoader(
            val_ds,
            batch_size=min(batch_size, len(val_ds)),
            shuffle=False,
            num_workers=num_workers,
            collate_fn=detection_collate_fn,
        )
        if len(val_ds) > 0
        else None
    )

    start_epoch = 1
    best_map = -1.0
    no_improve_epochs = 0
    history: list[dict[str, Any]] = []

    if freeze_epochs > 0:
        set_backbone_trainable(model, False)

    optimizer = torch.optim.AdamW(
        [p for p in model.parameters() if p.requires_grad],
        lr=lr,
        weight_decay=weight_decay,
    )
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max(1, epochs))

    if resume_checkpoint is not None and Path(resume_checkpoint).exists():
        ckpt = load_checkpoint(Path(resume_checkpoint), model, optimizer=None)
        start_epoch = int(ckpt.get("epoch", 0)) + 1
        best_map = float(ckpt.get("best_metric", -1.0))
        history = list(ckpt.get("history", []))
        if start_epoch > freeze_epochs:
            set_backbone_trainable(model, True)
            optimizer = torch.optim.AdamW(
                model.parameters(), lr=lr * 0.5, weight_decay=weight_decay
            )
            if ckpt.get("optimizer_state_dict") is not None:
                with contextlib.suppress(ValueError):
                    optimizer.load_state_dict(ckpt["optimizer_state_dict"])
            scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(
                optimizer, T_max=max(1, epochs - start_epoch + 1)
            )

    best_ckpt_path = ckpt_dir / "torchvision_best.pt"
    last_ckpt_path = ckpt_dir / "torchvision_last.pt"

    for epoch in range(start_epoch, epochs + 1):
        backbone_frozen = freeze_epochs > 0 and epoch <= freeze_epochs
        if freeze_epochs > 0 and epoch == freeze_epochs + 1:
            set_backbone_trainable(model, True)
            optimizer = torch.optim.AdamW(
                model.parameters(), lr=lr * 0.5, weight_decay=weight_decay
            )
            scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(
                optimizer, T_max=max(1, epochs - epoch + 1)
            )

        train_stats = train_one_epoch(
            model,
            train_loader,
            optimizer,
            epoch=epoch,
            grad_clip_norm=grad_clip,
            max_batches=max_train_batches,
            keep_backbone_bn_frozen=backbone_frozen,
        )
        scheduler.step()

        val_map_50 = 0.0
        val_dmg_f1 = 0.0
        if val_loader is not None and len(val_ds) > 0:
            val_eval = evaluate_detector(
                model,
                val_ds,
                cfg,
                mapping,
                max_images=len(val_ds) if max_train_batches is None else min(8, len(val_ds)),
            )
            val_map_50 = float(val_eval["detection_metrics"]["map_50"])
            val_dmg_f1 = float(val_eval["image_triage_metrics"]["damage_presence_f1"])

        row = {
            "epoch": epoch,
            **train_stats,
            "val_map_50": round(val_map_50, 4),
            "val_damage_presence_f1": round(val_dmg_f1, 4),
            "lr": round(float(optimizer.param_groups[0]["lr"]), 7),
        }
        history.append(row)

        monitor_score = val_map_50 if val_loader is not None else -train_stats["train_loss"]
        if monitor_score > best_map or best_map < 0.0:
            best_map = monitor_score
            no_improve_epochs = 0
            save_checkpoint(
                best_ckpt_path,
                model=model,
                optimizer=optimizer,
                epoch=epoch,
                best_metric=best_map,
                history=history,
                cfg=cfg,
                mapping=mapping,
                verify_backup=not smoke_only,
            )
        else:
            no_improve_epochs += 1

        save_checkpoint(
            last_ckpt_path,
            model=model,
            optimizer=optimizer,
            epoch=epoch,
            best_metric=best_map,
            history=history,
            cfg=cfg,
            mapping=mapping,
            verify_backup=False,
        )

        if patience > 0 and no_improve_epochs >= patience:
            break

    history_path = out_dirs["metrics_dir"] / (
        "_smoke_history.json" if smoke_only else "train_history.json"
    )
    history_path.write_text(json.dumps(history, indent=2), encoding="utf-8")

    return {
        "smoke_only": smoke_only,
        "history": history,
        "best_metric": best_map,
        "best_checkpoint": str(best_ckpt_path),
        "last_checkpoint": str(last_ckpt_path),
        "history_path": str(history_path),
    }
