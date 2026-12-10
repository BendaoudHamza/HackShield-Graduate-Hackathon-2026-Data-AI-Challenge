"""VehiDE VIA annotation inspection, validation, leak-free splitting, and dataset loading."""

from __future__ import annotations

import json
import os
import random
import shutil
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw
from sklearn.model_selection import train_test_split

from src.preprocessing import (
    DEFAULT_MEAN,
    DEFAULT_STD,
    apply_training_augmentations,
    letterbox_resize_with_boxes,
    normalize_image_array,
    sanitize_boxes,
)
from src.utils import get_class_name_to_id, get_vericlaim_to_yolo_id, get_yolo_names

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


@dataclass(slots=True)
class RegionAnnotation:
    """Normalized region bounding box and optional polygon coordinates from VIA JSON."""

    raw_label: str
    canonical_label: str
    class_id: int
    bbox_xyxy: list[float]
    polygon_points: list[tuple[float, float]] = field(default_factory=list)


@dataclass(slots=True)
class ImageRecord:
    """Validated image entry paired with normalized object detection targets."""

    image_id: str
    filename: str
    image_path: Path
    width: int
    height: int
    regions: list[RegionAnnotation] = field(default_factory=list)
    split_hint: str | None = None

    @property
    def is_damaged(self) -> bool:
        return len(self.regions) > 0


@dataclass(slots=True)
class DatasetLayout:
    """Resolved dataset directory structure uploaded by the user."""

    dataset_root: Path
    image_dirs: list[Path]
    train_annotation_path: Path
    val_annotation_path: Path | None = None
    all_json_files: list[Path] = field(default_factory=list)


@dataclass(slots=True)
class DatasetValidationSummary:
    """Diagnostic statistics produced by validating VIA annotations against image files."""

    total_entries: int = 0
    valid_images: int = 0
    damaged_images: int = 0
    intact_images: int = 0
    missing_image_files: list[str] = field(default_factory=list)
    corrupt_images: list[str] = field(default_factory=list)
    duplicate_images_skipped: int = 0
    total_valid_regions: int = 0
    dropped_degenerate_regions: int = 0
    unmapped_raw_labels: dict[str, int] = field(default_factory=dict)
    raw_label_counts: dict[str, int] = field(default_factory=dict)
    canonical_class_counts: dict[str, int] = field(default_factory=dict)
    bbox_area_ratios: list[float] = field(default_factory=list)


def discover_dataset_layout(
    dataset_root: str | Path,
    cfg: dict[str, Any] | None = None,
) -> DatasetLayout:
    """Validate uploaded dataset path and discover VIA annotation JSONs and image directories."""
    root = Path(dataset_root).expanduser()
    if not root.exists():
        raise FileNotFoundError(
            f"DATASET_ROOT does not exist: '{root}'.\n"
            "Verify that Google Drive is mounted or that your VehiDE dataset was uploaded "
            "to this exact folder."
        )
    if not root.is_dir():
        raise NotADirectoryError(f"DATASET_ROOT must be a directory: '{root}'")

    ds_cfg = (cfg or {}).get("dataset", {})
    train_name = str(ds_cfg.get("train_annotations", "0Train_via_annos.json"))
    val_name = str(ds_cfg.get("val_annotations", "0Val_via_annos.json"))
    subdir_candidates = list(
        ds_cfg.get(
            "image_subdir_candidates",
            [
                "image/image",
                "validation/validation",
                "image",
                "images",
                "train",
                "val",
                "validation",
                ".",
            ],
        )
    )

    json_files = sorted(p for p in root.rglob("*.json") if "checkpoint" not in p.name.lower())
    if not json_files:
        raise FileNotFoundError(
            f"No VIA annotation JSON files found inside '{root}'.\n"
            "Expected files such as 0Train_via_annos.json and 0Val_via_annos.json."
        )

    def _find_json(preferred: str) -> Path | None:
        direct = root / preferred
        if direct.exists():
            return direct
        for p in json_files:
            if p.name.lower() == preferred.lower():
                return p
        return None

    train_json = _find_json(train_name)
    val_json = _find_json(val_name)

    if train_json is None:
        train_candidates = [p for p in json_files if "train" in p.name.lower()]
        train_json = train_candidates[0] if train_candidates else json_files[0]
    if val_json is None:
        val_candidates = [p for p in json_files if "val" in p.name.lower() and p != train_json]
        val_json = val_candidates[0] if val_candidates else None

    image_dirs: list[Path] = []
    for sub in subdir_candidates:
        cand = (root / sub).resolve()
        if (
            cand.is_dir()
            and cand not in image_dirs
            and any(f.suffix.lower() in IMAGE_EXTENSIONS for f in cand.iterdir() if f.is_file())
        ):
            image_dirs.append(cand)

    if not image_dirs:
        for img_file in root.rglob("*"):
            if img_file.is_file() and img_file.suffix.lower() in IMAGE_EXTENSIONS:
                parent = img_file.parent.resolve()
                if parent not in image_dirs:
                    image_dirs.append(parent)
                if len(image_dirs) >= 8:
                    break

    if not image_dirs:
        raise FileNotFoundError(
            f"No image directories containing .jpg/.png files found inside '{root}'.\n"
            "Expected an image/ or images/ folder alongside VIA JSON annotations."
        )

    return DatasetLayout(
        dataset_root=root.resolve(),
        image_dirs=image_dirs,
        train_annotation_path=train_json.resolve(),
        val_annotation_path=val_json.resolve() if val_json else None,
        all_json_files=[p.resolve() for p in json_files],
    )


def _extract_via_entries(raw_data: Any) -> dict[str, dict[str, Any]]:
    """Support standard VIA top-level dict and _via_img_metadata wrapper."""
    if not isinstance(raw_data, dict):
        raise ValueError("VIA annotation JSON root must be an object/dictionary.")
    if isinstance(raw_data.get("_via_img_metadata"), dict):
        return {str(k): v for k, v in raw_data["_via_img_metadata"].items() if isinstance(v, dict)}
    return {
        str(k): v
        for k, v in raw_data.items()
        if isinstance(v, dict) and ("name" in v or "filename" in v or "regions" in v)
    }


def _extract_shape_bbox(
    shape_attrs: dict[str, Any],
) -> tuple[list[float] | None, list[tuple[float, float]]]:
    """Convert VIA polygon (all_points_x/y or flat VehiDE all_x/y), rect, ellipse, or circle."""
    shape_name = str(shape_attrs.get("name", "")).strip().lower()
    if (
        shape_name in {"polygon", "polyline"}
        or ("all_points_x" in shape_attrs and "all_points_y" in shape_attrs)
        or ("all_x" in shape_attrs and "all_y" in shape_attrs)
    ):
        xs = shape_attrs.get("all_points_x") or shape_attrs.get("all_x") or []
        ys = shape_attrs.get("all_points_y") or shape_attrs.get("all_y") or []
        if not xs or not ys or len(xs) != len(ys):
            return None, []
        fx = [float(v) for v in xs]
        fy = [float(v) for v in ys]
        pts = list(zip(fx, fy, strict=True))
        return [min(fx), min(fy), max(fx), max(fy)], pts

    if shape_name == "rect" or all(k in shape_attrs for k in ("x", "y", "width", "height")):
        x = float(shape_attrs["x"])
        y = float(shape_attrs["y"])
        w = float(shape_attrs["width"])
        h = float(shape_attrs["height"])
        return [x, y, x + w, y + h], []

    if shape_name == "ellipse" and all(k in shape_attrs for k in ("cx", "cy", "rx", "ry")):
        cx, cy = float(shape_attrs["cx"]), float(shape_attrs["cy"])
        rx, ry = float(shape_attrs["rx"]), float(shape_attrs["ry"])
        return [cx - rx, cy - ry, cx + rx, cy + ry], []

    if shape_name == "circle" and all(k in shape_attrs for k in ("cx", "cy", "r")):
        cx, cy, r = float(shape_attrs["cx"]), float(shape_attrs["cy"]), float(shape_attrs["r"])
        return [cx - r, cy - r, cx + r, cy + r], []

    return None, []


def _extract_region_label(
    region_attrs: dict[str, Any],
    preferred_keys: list[str],
) -> str | None:
    """Extract raw string label from VIA region_attributes safely."""
    for key in preferred_keys:
        val = region_attrs.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    for val in region_attrs.values():
        if isinstance(val, str) and val.strip():
            return val.strip()
        if isinstance(val, dict):
            for sub_k, sub_v in val.items():
                if sub_v is True or sub_v == "true":
                    return str(sub_k).strip()
    return None


def _resolve_image_file(filename: str, image_dirs: list[Path], dataset_root: Path) -> Path | None:
    """Resolve image filename across candidate subdirectories safely."""
    clean_name = filename.replace("\\", "/").lstrip("/")
    candidates = [
        *[d / clean_name for d in image_dirs],
        *[d / Path(clean_name).name for d in image_dirs],
        dataset_root / clean_name,
    ]
    for cand in candidates:
        if cand.is_file():
            return cand.resolve()
    return None


def parse_via_annotations(
    annotation_path: Path,
    image_dirs: list[Path],
    dataset_root: Path,
    mapping: dict[str, Any],
    *,
    min_box_size_px: float = 4.0,
    include_empty_images: bool = True,
    split_hint: str | None = None,
    strict_pixel_check: bool = True,
) -> tuple[list[ImageRecord], DatasetValidationSummary]:
    """Parse and validate VIA JSON annotations against real image files on disk."""
    with annotation_path.open("r", encoding="utf-8") as handle:
        raw_json = json.load(handle)

    entries = _extract_via_entries(raw_json)
    summary = DatasetValidationSummary(total_entries=len(entries))

    name_to_id = get_class_name_to_id(mapping)
    aliases = {
        str(k).strip().lower(): str(v).strip().lower()
        for k, v in mapping.get("raw_label_aliases", {}).items()
    }
    neg_labels = {str(x).strip().lower() for x in mapping.get("negative_labels", [])}
    preferred_keys = list(
        mapping.get(
            "region_attribute_keys",
            ["class", "damage", "name", "label", "type", "category", "identity"],
        )
    )

    seen_paths: set[Path] = set()
    resolved_items: list[tuple[str, Path, dict[str, Any]]] = []

    for img_key, entry in entries.items():
        filename = str(entry.get("filename") or entry.get("name") or img_key).strip()
        img_path = _resolve_image_file(filename, image_dirs, dataset_root)
        if img_path is None:
            summary.missing_image_files.append(filename)
            continue

        if img_path in seen_paths:
            summary.duplicate_images_skipped += 1
            continue
        seen_paths.add(img_path)
        resolved_items.append((filename, img_path, entry))

    def _validate_one_image(item: tuple[str, Path, dict[str, Any]]) -> tuple[int, int] | None:
        _, p, _ = item
        try:
            with Image.open(p) as im:
                if strict_pixel_check:
                    im.load()
                else:
                    im.verify()
                w, h = im.size
            if w <= 0 or h <= 0:
                return None
            return int(w), int(h)
        except Exception:
            return None

    if len(resolved_items) > 16:
        with ThreadPoolExecutor(max_workers=8) as pool:
            dims_list = list(pool.map(_validate_one_image, resolved_items))
    else:
        dims_list = [_validate_one_image(item) for item in resolved_items]

    records: list[ImageRecord] = []
    for (filename, img_path, entry), dims in zip(resolved_items, dims_list, strict=True):
        if dims is None:
            summary.corrupt_images.append(filename)
            continue
        width, height = dims

        raw_regions = entry.get("regions", [])
        region_list = (
            list(raw_regions.values())
            if isinstance(raw_regions, dict)
            else list(raw_regions)
            if isinstance(raw_regions, list)
            else []
        )

        valid_regions: list[RegionAnnotation] = []
        for reg in region_list:
            if not isinstance(reg, dict):
                continue
            if "shape_attributes" in reg or "region_attributes" in reg:
                shape_attrs = reg.get("shape_attributes", {})
                reg_attrs = reg.get("region_attributes", {})
            else:
                shape_attrs = reg
                reg_attrs = reg
            if not isinstance(shape_attrs, dict) or not isinstance(reg_attrs, dict):
                continue

            raw_label = _extract_region_label(reg_attrs, preferred_keys)
            if raw_label is None:
                continue
            low_raw = raw_label.lower().strip()
            summary.raw_label_counts[low_raw] = summary.raw_label_counts.get(low_raw, 0) + 1

            if low_raw in neg_labels:
                continue

            canonical = aliases.get(low_raw, low_raw)
            class_id = name_to_id.get(canonical)
            if class_id is None:
                summary.unmapped_raw_labels[low_raw] = (
                    summary.unmapped_raw_labels.get(low_raw, 0) + 1
                )
                continue

            bbox, poly = _extract_shape_bbox(shape_attrs)
            if bbox is None:
                summary.dropped_degenerate_regions += 1
                continue

            x1 = max(0.0, min(bbox[0], float(width)))
            y1 = max(0.0, min(bbox[1], float(height)))
            x2 = max(0.0, min(bbox[2], float(width)))
            y2 = max(0.0, min(bbox[3], float(height)))
            bw = x2 - x1
            bh = y2 - y1
            if bw < float(min_box_size_px) or bh < float(min_box_size_px):
                summary.dropped_degenerate_regions += 1
                continue

            area_ratio = (bw * bh) / float(width * height)
            summary.bbox_area_ratios.append(round(area_ratio, 6))
            summary.canonical_class_counts[canonical] = (
                summary.canonical_class_counts.get(canonical, 0) + 1
            )
            summary.total_valid_regions += 1

            valid_regions.append(
                RegionAnnotation(
                    raw_label=raw_label,
                    canonical_label=canonical,
                    class_id=class_id,
                    bbox_xyxy=[x1, y1, x2, y2],
                    polygon_points=poly,
                )
            )

        if not valid_regions and not include_empty_images:
            continue

        summary.valid_images += 1
        if valid_regions:
            summary.damaged_images += 1
        else:
            summary.intact_images += 1

        records.append(
            ImageRecord(
                image_id=f"{split_hint or 'all'}:{img_path.name}",
                filename=img_path.name,
                image_path=img_path,
                width=width,
                height=height,
                regions=valid_regions,
                split_hint=split_hint,
            )
        )

    return records, summary


def _dominant_stratify_key(rec: ImageRecord) -> str:
    if not rec.regions:
        return "non_damage"
    counts = Counter(r.canonical_label for r in rec.regions)
    return counts.most_common(1)[0][0]


def _safe_stratified_split(
    records: list[ImageRecord],
    *,
    second_fraction: float,
    seed: int,
) -> tuple[list[ImageRecord], list[ImageRecord]]:
    """Split records reproducibly, stratifying by dominant label whenever counts >= 2."""
    if len(records) < 2 or second_fraction <= 0.0:
        return list(records), []
    keys = [_dominant_stratify_key(r) for r in records]
    counts = Counter(keys)
    can_stratify = min(counts.values()) >= 2 and int(len(records) * second_fraction) >= len(counts)
    first, second = train_test_split(
        records,
        test_size=second_fraction,
        random_state=seed,
        stratify=keys if can_stratify else None,
    )
    return list(first), list(second)


def _subsample_stratified(
    records: list[ImageRecord],
    max_count: int | None,
    *,
    seed: int,
) -> list[ImageRecord]:
    if max_count is None or max_count <= 0 or len(records) <= max_count:
        return list(records)
    keep_frac = float(max_count) / float(len(records))
    drop_frac = max(0.01, min(0.99, 1.0 - keep_frac))
    selected, _ = _safe_stratified_split(records, second_fraction=drop_frac, seed=seed)
    return selected[:max_count]


def build_splits(
    train_records: list[ImageRecord],
    val_records: list[ImageRecord] | None = None,
    *,
    val_split_ratio: float = 0.5,
    seed: int = 42,
    max_train_images: int | None = None,
    max_val_images: int | None = None,
) -> dict[str, list[ImageRecord]]:
    """Build leak-free train/val/test splits preserving official train boundaries when provided."""
    if val_records:
        val_part, test_part = _safe_stratified_split(
            val_records,
            second_fraction=val_split_ratio,
            seed=seed,
        )
        train_part = list(train_records)
    else:
        train_part, hold_part = _safe_stratified_split(
            train_records,
            second_fraction=0.30,
            seed=seed,
        )
        val_part, test_part = _safe_stratified_split(
            hold_part,
            second_fraction=0.50,
            seed=seed + 1,
        )

    train_final = _subsample_stratified(train_part, max_train_images, seed=seed)
    val_final = _subsample_stratified(val_part, max_val_images, seed=seed + 2)
    test_final = _subsample_stratified(test_part, max_val_images, seed=seed + 3)

    # Enforce strict image_path disjointness across splits
    train_paths = {r.image_path for r in train_final}
    val_final = [r for r in val_final if r.image_path not in train_paths]
    used_paths = train_paths | {r.image_path for r in val_final}
    test_final = [r for r in test_final if r.image_path not in used_paths]

    return {"train": train_final, "val": val_final, "test": test_final}


class VehiDETorchDataset:
    """PyTorch-compatible Dataset returning normalized (3, H, W) tensors and XYXY targets."""

    def __init__(
        self,
        records: list[ImageRecord],
        pre_cfg: dict[str, Any],
        *,
        is_train: bool = False,
        seed: int = 42,
    ) -> None:
        self.records = records
        self.pre_cfg = pre_cfg
        self.is_train = is_train
        self.rng = np.random.default_rng(seed)
        self.target_size = int(pre_cfg.get("image_size", 320))
        self.pad_value = int(pre_cfg.get("pad_value", 114))
        self.flip_prob = float(pre_cfg.get("horizontal_flip_prob", 0.5))
        self.bright_jit = float(pre_cfg.get("brightness_jitter", 0.15))
        self.contrast_jit = float(pre_cfg.get("contrast_jitter", 0.15))
        mean_raw = pre_cfg.get("normalize_mean", list(DEFAULT_MEAN))
        std_raw = pre_cfg.get("normalize_std", list(DEFAULT_STD))
        self.mean = (float(mean_raw[0]), float(mean_raw[1]), float(mean_raw[2]))
        self.std = (float(std_raw[0]), float(std_raw[1]), float(std_raw[2]))

    def __len__(self) -> int:
        return len(self.records)

    def get_numpy_sample(
        self, idx: int
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, dict[str, float]]:
        """Load and preprocess one sample as pure NumPy arrays (no PyTorch dependency)."""
        rec = self.records[idx]
        with Image.open(rec.image_path) as img:
            rgb = img.convert("RGB")

        boxes = (
            np.asarray([r.bbox_xyxy for r in rec.regions], dtype=np.float32)
            if rec.regions
            else np.zeros((0, 4), dtype=np.float32)
        )
        labels = (
            np.asarray([r.class_id for r in rec.regions], dtype=np.int64)
            if rec.regions
            else np.zeros((0,), dtype=np.int64)
        )

        canvas, scaled_boxes, meta = letterbox_resize_with_boxes(
            rgb,
            boxes,
            target_size=self.target_size,
            pad_value=self.pad_value,
        )
        if self.is_train:
            canvas, scaled_boxes = apply_training_augmentations(
                canvas,
                scaled_boxes,
                horizontal_flip_prob=self.flip_prob,
                brightness_jitter=self.bright_jit,
                contrast_jitter=self.contrast_jit,
                rng=self.rng,
            )

        clean_boxes, clean_labels = sanitize_boxes(
            scaled_boxes,
            labels,
            self.target_size,
            self.target_size,
            min_box_size=2.0,
        )
        chw = normalize_image_array(canvas, mean=self.mean, std=self.std)
        return chw, clean_boxes, clean_labels, meta

    def __getitem__(self, idx: int) -> tuple[Any, dict[str, Any]]:
        import torch  # noqa: PLC0415

        chw, boxes_np, labels_np, _ = self.get_numpy_sample(idx)
        img_tensor = torch.from_numpy(chw)
        target = {
            "boxes": torch.from_numpy(boxes_np),
            "labels": torch.from_numpy(labels_np),
            "image_id": torch.tensor([idx], dtype=torch.int64),
        }
        return img_tensor, target


def detection_collate_fn(
    batch: list[tuple[Any, dict[str, Any]]],
) -> tuple[list[Any], list[dict[str, Any]]]:
    """Collate variable-length object detection samples for TorchVision detectors."""
    images = [item[0] for item in batch]
    targets = [item[1] for item in batch]
    return images, targets


def create_synthetic_via_smoke_fixture(root_dir: Path, num_images: int = 12) -> Path:
    """Create a tiny synthetic VIA dataset directory strictly for offline unit/smoke tests."""
    root = Path(root_dir)
    img_dir = root / "image"
    img_dir.mkdir(parents=True, exist_ok=True)

    train_annos: dict[str, Any] = {}
    val_annos: dict[str, Any] = {}
    classes = ["scratch", "dent", "broken_glass", "broken_lights", "non_damage"]
    rng = random.Random(42)

    for i in range(num_images):
        fname = f"smoke_{i:03d}.jpg"
        w, h = 400, 300
        img = Image.new("RGB", (w, h), color=(215, 220, 225))
        draw = ImageDraw.Draw(img)
        draw.rectangle([40, 70, 360, 240], fill=(160, 175, 190), outline=(40, 40, 40), width=4)

        cls_name = classes[i % len(classes)]
        regions: list[dict[str, Any]] = []
        if cls_name != "non_damage":
            x1 = rng.randint(70, 200)
            y1 = rng.randint(90, 150)
            x2 = x1 + rng.randint(50, 110)
            y2 = y1 + rng.randint(40, 80)
            draw.rectangle([x1, y1, x2, y2], outline=(190, 30, 30), width=4)
            regions.append(
                {
                    "shape_attributes": {
                        "name": "polygon",
                        "all_points_x": [x1, x2, x2, x1],
                        "all_points_y": [y1, y1, y2, y2],
                    },
                    "region_attributes": {"class": cls_name},
                }
            )
        img_path = img_dir / fname
        img.save(img_path, format="JPEG")
        entry = {
            "filename": fname,
            "size": img_path.stat().st_size,
            "regions": regions,
            "file_attributes": {},
        }
        if i < int(num_images * 0.7):
            train_annos[f"{fname}{i}"] = entry
        else:
            val_annos[f"{fname}{i}"] = entry

    (root / "0Train_via_annos.json").write_text(json.dumps(train_annos, indent=2), encoding="utf-8")
    (root / "0Val_via_annos.json").write_text(json.dumps(val_annos, indent=2), encoding="utf-8")
    return root


def load_negative_control_records(
    negative_dir: Path | str,
    *,
    exclude_filenames: set[str] | None = None,
    strict_pixel_check: bool = True,
) -> tuple[list[ImageRecord], dict[str, Any]]:
    """Load verified undamaged-vehicle photos strictly for specificity (TN/FP) testing."""
    root = Path(negative_dir)
    if not root.exists() or not root.is_dir():
        return [], {
            "status": "not_provided",
            "directory": str(root),
            "valid_images": 0,
            "corrupt_images": [],
            "excluded_overlap": [],
        }

    blocked = {fn.lower() for fn in (exclude_filenames or set())}
    records: list[ImageRecord] = []
    corrupt: list[str] = []
    excluded: list[str] = []
    seen_names: set[str] = set()

    for img_path in sorted(root.rglob("*")):
        if not img_path.is_file() or img_path.suffix.lower() not in IMAGE_EXTENSIONS:
            continue
        if img_path.name.lower() in blocked or img_path.name.lower() in seen_names:
            excluded.append(img_path.name)
            continue
        try:
            with Image.open(img_path) as im:
                if strict_pixel_check:
                    im.load()
                rgb = im.convert("RGB")
                w, h = rgb.size
        except Exception:
            corrupt.append(img_path.name)
            continue
        if w <= 0 or h <= 0:
            corrupt.append(img_path.name)
            continue
        seen_names.add(img_path.name.lower())
        records.append(
            ImageRecord(
                image_id=f"neg:{img_path.name}",
                filename=img_path.name,
                image_path=img_path.resolve(),
                width=w,
                height=h,
                regions=[],
                split_hint="negative_control",
            )
        )

    return records, {
        "status": "ready" if records else "empty",
        "directory": str(root.resolve()),
        "valid_images": len(records),
        "corrupt_images": corrupt,
        "excluded_overlap": excluded,
    }


def export_yolo_dataset(
    splits: dict[str, list[ImageRecord]],
    mapping: dict[str, Any],
    output_dir: Path,
    *,
    copy_images: bool = False,
) -> Path:
    """Convert leak-free VIA splits into Ultralytics YOLO directory layout + data.yaml."""
    import yaml  # noqa: PLC0415

    out_root = Path(output_dir).resolve()
    vc_to_yolo = get_vericlaim_to_yolo_id(mapping)
    yolo_names = get_yolo_names(mapping)

    split_paths: dict[str, str] = {}
    for split_name in ("train", "val", "test"):
        items = splits.get(split_name, [])
        if not items:
            continue
        img_dir = out_root / "images" / split_name
        lbl_dir = out_root / "labels" / split_name
        img_dir.mkdir(parents=True, exist_ok=True)
        lbl_dir.mkdir(parents=True, exist_ok=True)

        # Remove stale labels from earlier partial exports so sample counts stay exact
        for stale_lbl in lbl_dir.glob("*.txt"):
            stale_lbl.unlink()
        for stale_img in img_dir.iterdir():
            if stale_img.is_file() or stale_img.is_symlink():
                stale_img.unlink()

        seen_stems: dict[str, int] = {}
        copy_jobs: list[tuple[Path, Path]] = []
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

            lines: list[str] = []
            iw = max(1.0, float(rec.width))
            ih = max(1.0, float(rec.height))
            for reg in rec.regions:
                y_cls = vc_to_yolo.get(int(reg.class_id))
                if y_cls is None:
                    continue
                x1, y1, x2, y2 = reg.bbox_xyxy
                x1c = max(0.0, min(iw, float(x1)))
                y1c = max(0.0, min(ih, float(y1)))
                x2c = max(0.0, min(iw, float(x2)))
                y2c = max(0.0, min(ih, float(y2)))
                bw = x2c - x1c
                bh = y2c - y1c
                if bw <= 0.0 or bh <= 0.0:
                    continue
                cx = min(1.0, max(0.0, ((x1c + x2c) * 0.5) / iw))
                cy = min(1.0, max(0.0, ((y1c + y2c) * 0.5) / ih))
                nw = min(1.0, max(1e-5, bw / iw))
                nh = min(1.0, max(1e-5, bh / ih))
                lines.append(f"{y_cls} {cx:.6f} {cy:.6f} {nw:.6f} {nh:.6f}")

            dst_lbl.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")

        if copy_jobs:
            with ThreadPoolExecutor(max_workers=8) as pool:
                list(pool.map(lambda pair: shutil.copy2(pair[0], pair[1]), copy_jobs))

        split_paths[split_name] = f"images/{split_name}"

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
    return data_yaml_path


def write_dataset_audit_report(
    train_summary: DatasetValidationSummary,
    val_summary: DatasetValidationSummary | None,
    splits: dict[str, list[ImageRecord]],
    output_path: Path,
    *,
    negative_audit: dict[str, Any] | None = None,
) -> Path:
    """Persist reproducible audit JSON documenting valid counts & exact excluded filenames."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "train_validation": {
            "total_entries": train_summary.total_entries,
            "valid_images": train_summary.valid_images,
            "damaged_images": train_summary.damaged_images,
            "intact_images": train_summary.intact_images,
            "total_valid_regions": train_summary.total_valid_regions,
            "dropped_degenerate_regions": train_summary.dropped_degenerate_regions,
            "missing_image_files": train_summary.missing_image_files,
            "corrupt_images": train_summary.corrupt_images,
            "unmapped_raw_labels": train_summary.unmapped_raw_labels,
            "canonical_class_counts": train_summary.canonical_class_counts,
        },
        "val_validation": (
            {
                "total_entries": val_summary.total_entries,
                "valid_images": val_summary.valid_images,
                "damaged_images": val_summary.damaged_images,
                "intact_images": val_summary.intact_images,
                "total_valid_regions": val_summary.total_valid_regions,
                "dropped_degenerate_regions": val_summary.dropped_degenerate_regions,
                "missing_image_files": val_summary.missing_image_files,
                "corrupt_images": val_summary.corrupt_images,
                "unmapped_raw_labels": val_summary.unmapped_raw_labels,
                "canonical_class_counts": val_summary.canonical_class_counts,
            }
            if val_summary is not None
            else None
        ),
        "final_splits": {
            k: {
                "images": len(v),
                "damaged_images": sum(1 for r in v if r.is_damaged),
                "intact_images": sum(1 for r in v if not r.is_damaged),
                "regions": sum(len(r.regions) for r in v),
            }
            for k, v in splits.items()
        },
        "negative_controls": negative_audit or {"status": "not_checked"},
    }
    out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return out
