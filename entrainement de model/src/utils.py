"""Configuration loading, CPU-only runtime enforcement, seeding, and timing helpers."""

from __future__ import annotations

import hashlib
import json
import os
import random
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import yaml

WORKSPACE_ROOT = Path(__file__).resolve().parents[1]


def load_config(config_path: Path | None = None) -> dict[str, Any]:
    """Load YAML training and inference configuration."""
    target = Path(config_path) if config_path else (WORKSPACE_ROOT / "config.yaml")
    if not target.exists():
        raise FileNotFoundError(f"Configuration file not found: {target}")
    with target.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"Invalid YAML structure in {target}")
    return data


def load_class_mapping(mapping_path: Path | None = None) -> dict[str, Any]:
    """Load VehiDE class mapping, raw VIA aliases, and VeriClaim severity rules."""
    target = (
        Path(mapping_path) if mapping_path else (WORKSPACE_ROOT / "configs" / "class_mapping.json")
    )
    if not target.exists():
        raise FileNotFoundError(f"Class mapping file not found: {target}")
    with target.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"Invalid JSON structure in {target}")
    return data


def get_id_to_class_name(mapping: dict[str, Any]) -> dict[int, str]:
    """Build {class_id: canonical_name} dictionary including background id 0."""
    id_map: dict[int, str] = {0: str(mapping.get("background_class", {}).get("name", "background"))}
    for item in mapping.get("classes", []):
        id_map[int(item["id"])] = str(item["name"])
    return id_map


def get_class_name_to_id(mapping: dict[str, Any]) -> dict[str, int]:
    """Build {canonical_name: class_id} lookup excluding background."""
    return {str(item["name"]): int(item["id"]) for item in mapping.get("classes", [])}


def get_yolo_names(mapping: dict[str, Any]) -> dict[int, str]:
    """Return 0-indexed YOLO class mapping {0: 'scratch', ...} cleanly synced with class_mapping."""
    names: dict[int, str] = {}
    for idx, item in enumerate(sorted(mapping.get("classes", []), key=lambda x: int(x["id"]))):
        yolo_idx = int(item.get("yolo_id", idx))
        names[yolo_idx] = str(item["name"])
    return names


def get_yolo_to_vericlaim_id(mapping: dict[str, Any]) -> dict[int, int]:
    """Map contiguous 0-based YOLO class IDs back to 1-based VeriClaim damage class IDs."""
    id_map: dict[int, int] = {}
    for idx, item in enumerate(sorted(mapping.get("classes", []), key=lambda x: int(x["id"]))):
        yolo_idx = int(item.get("yolo_id", idx))
        id_map[yolo_idx] = int(item["id"])
    return id_map


def get_vericlaim_to_yolo_id(mapping: dict[str, Any]) -> dict[int, int]:
    """Map 1-based VeriClaim damage class IDs to contiguous 0-based YOLO class IDs."""
    return {vc_id: y_id for y_id, vc_id in get_yolo_to_vericlaim_id(mapping).items()}


def file_sha256(path: Path) -> str:
    """Compute exact SHA-256 hex digest streaming 1 MB chunks cleanly."""
    h = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def backup_checkpoint_verified(
    checkpoint_path: Path,
    backup_dir: Path | None = None,
) -> dict[str, Any] | None:
    """Copy an existing checkpoint into backups/ and verify byte-size + SHA-256 before writes."""
    src = Path(checkpoint_path)
    if not src.exists():
        return None
    src_size = int(src.stat().st_size)
    if src_size <= 0:
        raise RuntimeError(f"Refusing to back up empty checkpoint file: '{src}'.")

    src_sha = file_sha256(src)
    target_dir = Path(backup_dir) if backup_dir else (src.parent / "backups")
    target_dir.mkdir(parents=True, exist_ok=True)

    # Reuse identical verified backup if already preserved on disk
    tag = src_sha[:12]
    existing_matches = sorted(target_dir.glob(f"{src.stem}_backup_*_{tag}{src.suffix}"))
    for existing in existing_matches:
        if existing.stat().st_size == src_size and file_sha256(existing) == src_sha:
            return {
                "source": str(src),
                "backup": str(existing),
                "size_bytes": src_size,
                "sha256": src_sha,
                "verified": True,
                "reused_existing": True,
            }

    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    dst = target_dir / f"{src.stem}_backup_{stamp}_{tag}{src.suffix}"
    shutil.copy2(src, dst)

    if not dst.exists():
        raise RuntimeError(f"Backup verification failed: '{dst}' was not created.")
    dst_size = int(dst.stat().st_size)
    dst_sha = file_sha256(dst)
    if dst_size != src_size or dst_sha != src_sha:
        raise RuntimeError(
            f"Backup verification mismatch for '{src}' -> '{dst}': "
            f"size {src_size} vs {dst_size}, sha {src_sha} vs {dst_sha}."
        )
    return {
        "source": str(src),
        "backup": str(dst),
        "size_bytes": src_size,
        "sha256": src_sha,
        "verified": True,
        "reused_existing": False,
    }


def preserve_existing_checkpoints(checkpoints_dir: Path) -> list[dict[str, Any]]:
    """Back up and verify any existing non-empty checkpoints before training runs."""
    ckpt_root = Path(checkpoints_dir)
    if not ckpt_root.exists():
        return []
    backup_root = ckpt_root / "backups"
    preserved: list[dict[str, Any]] = []
    candidates = [
        ckpt_root / "best_checkpoint.pt",
        ckpt_root / "last_checkpoint.pt",
        ckpt_root / "yolo11_best.pt",
        ckpt_root / "yolo_train" / "weights" / "best.pt",
        ckpt_root / "yolo_train" / "weights" / "last.pt",
    ]
    for cand in candidates:
        if cand.exists() and cand.is_file() and cand.stat().st_size > 0:
            rec = backup_checkpoint_verified(cand, backup_dir=backup_root)
            if rec is not None:
                preserved.append(rec)
    return preserved


def detect_runtime_hardware(
    preferred: str = "auto",
    *,
    num_threads: int = 2,
) -> dict[str, Any]:
    """Inspect active GPU/CPU hardware transparently without hiding CPU fallback."""
    pref = preferred.strip().lower()
    os.environ["OMP_NUM_THREADS"] = str(max(1, int(num_threads)))
    os.environ["MKL_NUM_THREADS"] = str(max(1, int(num_threads)))

    if pref == "cpu":
        return configure_cpu_environment(num_threads=num_threads)

    device = "cpu"
    gpu_name: str | None = None
    vram_gb: float | None = None
    torch_version: str | None = None
    cuda_available = False

    try:
        import torch  # noqa: PLC0415

        torch.set_num_threads(max(1, int(num_threads)))
        torch_version = str(torch.__version__)
        cuda_available = bool(torch.cuda.is_available())
        if cuda_available:
            device = "cuda:0" if pref in {"auto", "cuda", "cuda:0"} else pref
            gpu_name = str(torch.cuda.get_device_name(0))
            props = torch.cuda.get_device_properties(0)
            vram_gb = round(float(props.total_memory) / (1024.0**3), 2)
    except Exception:
        torch_version = None

    return {
        "device": device,
        "cuda_available": cuda_available,
        "gpu_name": gpu_name,
        "vram_gb": vram_gb,
        "num_threads": max(1, int(num_threads)),
        "cpu_count": os.cpu_count() or 1,
        "torch_version": torch_version,
    }


def resolve_training_profile(
    cfg: dict[str, Any],
    hardware: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Select GPU primary profile (YOLO11s@640) or explicit CPU fallback (YOLO11n@416)."""
    hw_cfg = cfg.get("hardware", {})
    model_cfg = cfg.get("model", {})
    pre_cfg = cfg.get("preprocessing", {})
    tr_cfg = cfg.get("training", {})
    ds_cfg = cfg.get("dataset", {})

    hw = hardware or detect_runtime_hardware(
        preferred=str(hw_cfg.get("device", "auto")),
        num_threads=int(hw_cfg.get("num_threads", 2)),
    )
    use_gpu = bool(hw.get("cuda_available")) and hw.get("device", "cpu") != "cpu"
    allow_cpu_fallback = bool(hw_cfg.get("allow_cpu_fallback", True))

    if use_gpu:
        return {
            "mode": "gpu_primary",
            "device": str(hw["device"]),
            "architecture": str(model_cfg.get("architecture", "yolo11s")),
            "image_size": int(pre_cfg.get("image_size", 640)),
            "batch_size": int(tr_cfg.get("batch_size", 16)),
            "epochs": int(tr_cfg.get("epochs", 30)),
            "max_train_images": ds_cfg.get("max_train_images"),
            "max_val_images": ds_cfg.get("max_val_images"),
        }

    if not allow_cpu_fallback:
        raise RuntimeError(
            "No CUDA GPU detected and hardware.allow_cpu_fallback is false. "
            "Enable T4 GPU in Google Colab or set allow_cpu_fallback: true."
        )

    return {
        "mode": "cpu_fallback",
        "device": "cpu",
        "architecture": str(model_cfg.get("cpu_fallback_architecture", "yolo11n")),
        "image_size": int(pre_cfg.get("cpu_fallback_image_size", 416)),
        "batch_size": int(tr_cfg.get("cpu_fallback_batch_size", 8)),
        "epochs": int(tr_cfg.get("cpu_fallback_epochs", 8)),
        "max_train_images": ds_cfg.get("max_train_images")
        or tr_cfg.get("cpu_fallback_max_train_images", 2500),
        "max_val_images": ds_cfg.get("max_val_images")
        or tr_cfg.get("cpu_fallback_max_val_images", 400),
    }


def configure_cpu_environment(num_threads: int = 2) -> dict[str, Any]:
    """Force CPU-only execution (disabling CUDA visibility) and configure thread count."""
    os.environ["CUDA_VISIBLE_DEVICES"] = ""
    os.environ["OMP_NUM_THREADS"] = str(max(1, int(num_threads)))
    os.environ["MKL_NUM_THREADS"] = str(max(1, int(num_threads)))

    torch_version: str | None = None
    cuda_available = False
    device = "cpu"

    try:
        import torch  # noqa: PLC0415

        torch.set_num_threads(max(1, int(num_threads)))
        torch_version = str(torch.__version__)
        cuda_available = bool(torch.cuda.is_available())
    except Exception:
        torch_version = None

    return {
        "device": device,
        "cuda_visible_devices": os.environ["CUDA_VISIBLE_DEVICES"],
        "cuda_available": cuda_available,
        "num_threads": max(1, int(num_threads)),
        "cpu_count": os.cpu_count() or 1,
        "torch_version": torch_version,
    }


def set_global_seed(seed: int = 42) -> None:
    """Set deterministic RNG seeds across Python, NumPy, and PyTorch (when importable)."""
    random.seed(seed)
    np.random.seed(seed)
    try:
        import torch  # noqa: PLC0415

        torch.manual_seed(seed)
    except Exception:
        pass


def ensure_output_dirs(
    cfg: dict[str, Any],
    workspace_root: Path | None = None,
) -> dict[str, Path]:
    """Create and return resolved output directory paths from config."""
    root = Path(workspace_root) if workspace_root else WORKSPACE_ROOT
    paths_cfg = cfg.get("paths", {})
    out: dict[str, Path] = {}
    for key in ("checkpoints_dir", "metrics_dir", "predictions_dir", "exported_model_dir"):
        rel = paths_cfg.get(key, f"outputs/{key.removesuffix('_dir')}")
        full = (root / rel).resolve()
        full.mkdir(parents=True, exist_ok=True)
        out[key] = full
    return out


def estimate_epoch_seconds(
    measured_batch_seconds: float,
    total_batches: int,
    epochs: int = 1,
) -> dict[str, float]:
    """Extrapolate epoch and total wall-clock minutes strictly from measured mini-batch time."""
    if measured_batch_seconds <= 0 or total_batches <= 0 or epochs <= 0:
        return {"seconds_per_epoch": 0.0, "total_seconds": 0.0, "total_minutes": 0.0}
    per_epoch = float(measured_batch_seconds) * float(total_batches)
    total_sec = per_epoch * float(epochs)
    return {
        "seconds_per_epoch": round(per_epoch, 2),
        "total_seconds": round(total_sec, 2),
        "total_minutes": round(total_sec / 60.0, 2),
    }
