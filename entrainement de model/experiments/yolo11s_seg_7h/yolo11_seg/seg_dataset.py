"""VehiDE VIA polygon dataset loader (exact baseline split parity) & YOLO-seg exporter."""

from __future__ import annotations

import json
import os
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import yaml

EXPERIMENT_DIR = Path(__file__).resolve().parents[1]
PARENT_WORKSPACE = Path(__file__).resolve().parents[3]


def ensure_parent_workspace_on_path() -> Path:
    """Expose parent workspace read-only helpers without modifying parent files."""
    if str(PARENT_WORKSPACE) not in sys.path:
        sys.path.insert(0, str(PARENT_WORKSPACE))
    return PARENT_WORKSPACE


def load_experiment_config(config_path: Path | None = None) -> dict[str, Any]:
    """Load the isolated 7-hour YOLO11s-seg experiment YAML configuration."""
    target = Path(config_path) if config_path else (EXPERIMENT_DIR / "config.yaml")
    if not target.exists():
        raise FileNotFoundError(f"Experiment config not found: {target}")
    data = yaml.safe_load(target.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Invalid experiment YAML in {target}")
    return data


def _resolve_rel(exp_dir: Path, rel_or_abs: str) -> Path:
    p = Path(rel_or_abs)
    return p.resolve() if p.is_absolute() else (exp_dir / p).resolve()


def load_audited_vehide_splits(
    exp_cfg: dict[str, Any],
    *,
    exp_dir: Path = EXPERIMENT_DIR,
) -> dict[str, Any]:
    """Load VehiDE using identical seed=42 & strict pixel audit as YOLO11s baseline."""
    ensure_parent_workspace_on_path()
    from src.dataset import (  # noqa: PLC0415
        build_splits,
        discover_dataset_layout,
        load_negative_control_records,
        parse_via_annotations,
    )
    from src.utils import load_class_mapping, load_config  # noqa: PLC0415

    ds_cfg = exp_cfg.get("dataset", {})
    parent_cfg = load_config(_resolve_rel(exp_dir, str(ds_cfg["parent_config"])))
    mapping = load_class_mapping(_resolve_rel(exp_dir, str(ds_cfg["class_mapping"])))
    vehide_root = _resolve_rel(exp_dir, str(ds_cfg["vehide_root"]))
    neg_dir = _resolve_rel(
        exp_dir, str(ds_cfg.get("negative_controls_dir", "../../data/negative_controls"))
    )

    layout = discover_dataset_layout(vehide_root, parent_cfg)
    min_box_px = float(ds_cfg.get("min_box_size_px", 4.0))
    strict_pixels = bool(ds_cfg.get("strict_pixel_decode_audit", True))
    seed = int(exp_cfg.get("experiment", {}).get("seed", 42))
    val_ratio = float(ds_cfg.get("val_split_ratio", 0.5))

    train_recs, train_summary = parse_via_annotations(
        layout.train_annotation_path,
        layout.image_dirs,
        layout.dataset_root,
        mapping,
        min_box_size_px=min_box_px,
        include_empty_images=True,
        split_hint="train",
        strict_pixel_check=strict_pixels,
    )
    val_recs: list[Any] | None = None
    val_summary = None
    if (
        layout.val_annotation_path is not None
        and layout.val_annotation_path != layout.train_annotation_path
    ):
        val_recs, val_summary = parse_via_annotations(
            layout.val_annotation_path,
            layout.image_dirs,
            layout.dataset_root,
            mapping,
            min_box_size_px=min_box_px,
            include_empty_images=True,
            split_hint="val",
            strict_pixel_check=strict_pixels,
        )

    splits = build_splits(
        train_recs,
        val_records=val_recs,
        val_split_ratio=val_ratio,
        seed=seed,
    )
    all_names = {r.filename for r in train_recs} | (
        {r.filename for r in val_recs} if val_recs else set()
    )
    neg_records, neg_audit = load_negative_control_records(
        neg_dir,
        exclude_filenames=all_names,
        strict_pixel_check=strict_pixels,
    )

    return {
        "mapping": mapping,
        "layout": layout,
        "train_summary": train_summary,
        "val_summary": val_summary,
        "splits": splits,
        "negative_records": neg_records,
        "negative_audit": neg_audit,
    }


def _polygon_area_px(pts: list[tuple[float, float]]) -> float:
    n = len(pts)
    if n < 3:
        return 0.0
    total = 0.0
    for i in range(n):
        j = (i + 1) % n
        total += pts[i][0] * pts[j][1] - pts[j][0] * pts[i][1]
    return abs(total) * 0.5


def format_yolo_seg_label_lines(
    regions: list[Any],
    *,
    img_width: int,
    img_height: int,
    vc_to_yolo: dict[int, int],
    min_polygon_points: int = 3,
) -> tuple[list[str], dict[str, int]]:
    """Serialize VehiDE polygons into Ultralytics YOLO-seg lines: `cls x1 y1 x2 y2 ...`."""
    iw = max(1.0, float(img_width))
    ih = max(1.0, float(img_height))
    lines: list[str] = []
    stats = {"polygons": 0, "rect_fallbacks": 0, "skipped_zero_area": 0}

    for reg in regions:
        y_cls = vc_to_yolo.get(int(reg.class_id))
        if y_cls is None:
            continue

        pts = list(getattr(reg, "polygon_points", []) or [])
        if len(pts) >= min_polygon_points and _polygon_area_px(pts) >= 1.0:
            stats["polygons"] += 1
        elif len(getattr(reg, "bbox_xyxy", [])) == 4:
            x1, y1, x2, y2 = reg.bbox_xyxy
            if (x2 - x1) < 1.0 or (y2 - y1) < 1.0:
                stats["skipped_zero_area"] += 1
                continue
            pts = [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]
            stats["rect_fallbacks"] += 1
        else:
            stats["skipped_zero_area"] += 1
            continue

        coords: list[str] = []
        for px, py in pts:
            nx = min(1.0, max(0.0, float(px) / iw))
            ny = min(1.0, max(0.0, float(py) / ih))
            coords.append(f"{nx:.6f} {ny:.6f}")
        lines.append(f"{y_cls} " + " ".join(coords))

    return lines, stats


def export_yolo_seg_dataset(
    splits: dict[str, list[Any]],
    mapping: dict[str, Any],
    output_dir: Path,
    *,
    copy_images: bool = False,
    min_polygon_points: int = 3,
) -> tuple[Path, dict[str, Any]]:
    """Materialize Ultralytics YOLO segmentation dataset (polygon TXT + data.yaml)."""
    ensure_parent_workspace_on_path()
    from src.utils import get_vericlaim_to_yolo_id, get_yolo_names  # noqa: PLC0415

    out_root = Path(output_dir).resolve()
    vc_to_yolo = get_vericlaim_to_yolo_id(mapping)
    yolo_names = get_yolo_names(mapping)

    split_paths: dict[str, str] = {}
    export_stats: dict[str, Any] = {}

    for split_name in ("train", "val", "test"):
        items = splits.get(split_name, [])
        if not items:
            continue

        img_dir = out_root / "images" / split_name
        lbl_dir = out_root / "labels" / split_name
        img_dir.mkdir(parents=True, exist_ok=True)
        lbl_dir.mkdir(parents=True, exist_ok=True)

        for stale_lbl in lbl_dir.glob("*.txt"):
            stale_lbl.unlink()
        for stale_img in img_dir.iterdir():
            if stale_img.is_file() or stale_img.is_symlink():
                stale_img.unlink()

        seen_stems: dict[str, int] = {}
        copy_jobs: list[tuple[Path, Path]] = []
        agg = {"images": len(items), "polygons": 0, "rect_fallbacks": 0, "skipped_zero_area": 0}

        for rec in items:
            stem = Path(rec.filename).stem
            suffix = rec.image_path.suffix or ".jpg"
            count = seen_stems.get(stem, 0)
            seen_stems[stem] = count + 1
            unique_stem = stem if count == 0 else f"{stem}_{count}"

            dst_img = img_dir / f"{unique_stem}{suffix}"
            dst_lbl = lbl_dir / f"{unique_stem}.txt"

            if copy_images:
                copy_jobs.append((rec.image_path, dst_img))
            else:
                try:
                    os.symlink(rec.image_path.resolve(), dst_img)
                except OSError:
                    copy_jobs.append((rec.image_path, dst_img))

            lines, st = format_yolo_seg_label_lines(
                rec.regions,
                img_width=rec.width,
                img_height=rec.height,
                vc_to_yolo=vc_to_yolo,
                min_polygon_points=min_polygon_points,
            )
            agg["polygons"] += st["polygons"]
            agg["rect_fallbacks"] += st["rect_fallbacks"]
            agg["skipped_zero_area"] += st["skipped_zero_area"]
            dst_lbl.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")

        if copy_jobs:
            with ThreadPoolExecutor(max_workers=8) as pool:
                list(pool.map(lambda pair: shutil.copy2(pair[0], pair[1]), copy_jobs))

        split_paths[split_name] = f"images/{split_name}"
        export_stats[split_name] = agg

    yaml_payload: dict[str, Any] = {
        "path": str(out_root),
        "train": split_paths.get("train", "images/train"),
        "val": split_paths.get("val", split_paths.get("train", "images/val")),
        "nc": len(yolo_names),
        "names": {int(k): str(v) for k, v in sorted(yolo_names.items())},
    }
    if "test" in split_paths:
        yaml_payload["test"] = split_paths["test"]

    data_yaml_path = out_root / "data.yaml"
    data_yaml_path.write_text(yaml.safe_dump(yaml_payload, sort_keys=False), encoding="utf-8")
    (out_root / "seg_export_stats.json").write_text(
        json.dumps(export_stats, indent=2), encoding="utf-8"
    )
    return data_yaml_path, export_stats
