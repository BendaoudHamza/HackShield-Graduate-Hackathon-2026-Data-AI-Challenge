"""Tests for schema-agnostic VehiDE VIA loading, validation, and leak-free splitting."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from PIL import Image

WORKSPACE_DIR = Path(__file__).resolve().parents[1]
if str(WORKSPACE_DIR) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_DIR))

from src.dataset import (  # noqa: E402
    build_splits,
    create_synthetic_via_smoke_fixture,
    discover_dataset_layout,
    export_yolo_dataset,
    load_negative_control_records,
    parse_via_annotations,
)
from src.utils import load_class_mapping, load_config  # noqa: E402


def test_discover_dataset_layout_errors_clearly_when_missing(tmp_path: Path) -> None:
    missing = tmp_path / "does_not_exist"
    with pytest.raises(FileNotFoundError, match="DATASET_ROOT does not exist"):
        discover_dataset_layout(missing)


def test_parse_via_annotations_polygons_rects_dict_and_aliases(tmp_path: Path) -> None:
    img_dir = tmp_path / "images"
    img_dir.mkdir()

    ok_img = img_dir / "car_ok.jpg"
    Image.new("RGB", (640, 480), color=(180, 180, 180)).save(ok_img)

    intact_img = img_dir / "car_clean.jpg"
    Image.new("RGB", (640, 480), color=(200, 200, 200)).save(intact_img)

    corrupt_img = img_dir / "car_corrupt.jpg"
    corrupt_img.write_bytes(b"not-a-valid-jpeg")

    via_payload = {
        "_via_img_metadata": {
            "car_ok.jpg1": {
                "filename": "car_ok.jpg",
                "regions": {
                    "0": {
                        "shape_attributes": {
                            "name": "polygon",
                            "all_points_x": [40, 160, 160, 40],
                            "all_points_y": [50, 50, 180, 180],
                        },
                        "region_attributes": {"class": "mop_lom"},
                    },
                    "1": {
                        "shape_attributes": {
                            "name": "rect",
                            "x": 200,
                            "y": 100,
                            "width": 120,
                            "height": 80,
                        },
                        "region_attributes": {"damage": "vo_kinh"},
                    },
                    "2": {
                        "shape_attributes": {
                            "name": "rect",
                            "x": 10,
                            "y": 10,
                            "width": 2,
                            "height": 2,
                        },
                        "region_attributes": {"class": "scratch"},
                    },
                    "3": {
                        "shape_attributes": {
                            "name": "rect",
                            "x": 300,
                            "y": 200,
                            "width": 40,
                            "height": 40,
                        },
                        "region_attributes": {"class": "unknown_mystery_defect"},
                    },
                },
            },
            "car_clean.jpg2": {
                "filename": "car_clean.jpg",
                "regions": [
                    {
                        "shape_attributes": {
                            "name": "rect",
                            "x": 20,
                            "y": 20,
                            "width": 100,
                            "height": 100,
                        },
                        "region_attributes": {"class": "non_damage"},
                    }
                ],
            },
            "car_missing.jpg3": {
                "filename": "car_missing.jpg",
                "regions": [],
            },
            "car_corrupt.jpg4": {
                "filename": "car_corrupt.jpg",
                "regions": [],
            },
        }
    }
    anno_path = tmp_path / "0Train_via_annos.json"
    anno_path.write_text(json.dumps(via_payload), encoding="utf-8")

    cfg = load_config(WORKSPACE_DIR / "config.yaml")
    mapping = load_class_mapping(WORKSPACE_DIR / "configs" / "class_mapping.json")
    layout = discover_dataset_layout(tmp_path, cfg)

    records, summary = parse_via_annotations(
        layout.train_annotation_path,
        layout.image_dirs,
        layout.dataset_root,
        mapping,
        min_box_size_px=4.0,
    )

    assert summary.valid_images == 2
    assert summary.damaged_images == 1
    assert summary.intact_images == 1
    assert summary.missing_image_files == ["car_missing.jpg"]
    assert summary.corrupt_images == ["car_corrupt.jpg"]
    assert summary.dropped_degenerate_regions == 1
    assert summary.unmapped_raw_labels == {"unknown_mystery_defect": 1}

    by_name = {r.filename: r for r in records}
    labels = [reg.canonical_label for reg in by_name["car_ok.jpg"].regions]
    assert labels == ["dent", "broken_glass"]
    assert len(by_name["car_clean.jpg"].regions) == 0


def test_build_splits_enforces_zero_image_leakage(tmp_path: Path) -> None:
    smoke_root = create_synthetic_via_smoke_fixture(tmp_path / "smoke", num_images=20)
    cfg = load_config(WORKSPACE_DIR / "config.yaml")
    mapping = load_class_mapping(WORKSPACE_DIR / "configs" / "class_mapping.json")
    layout = discover_dataset_layout(smoke_root, cfg)

    train_rec, _ = parse_via_annotations(
        layout.train_annotation_path,
        layout.image_dirs,
        layout.dataset_root,
        mapping,
        split_hint="train",
    )
    assert layout.val_annotation_path is not None
    val_rec, _ = parse_via_annotations(
        layout.val_annotation_path,
        layout.image_dirs,
        layout.dataset_root,
        mapping,
        split_hint="val",
    )

    splits = build_splits(train_rec, val_rec, seed=42)
    t_paths = {r.image_path for r in splits["train"]}
    v_paths = {r.image_path for r in splits["val"]}
    te_paths = {r.image_path for r in splits["test"]}

    assert t_paths and v_paths and te_paths
    assert t_paths.isdisjoint(v_paths)
    assert v_paths.isdisjoint(te_paths)
    assert t_paths.isdisjoint(te_paths)

    # Also test single-file split mode (val_records=None)
    single_splits = build_splits(train_rec, val_records=None, seed=42)
    assert len(single_splits["train"]) > 0
    assert {r.image_path for r in single_splits["train"]}.isdisjoint(
        {r.image_path for r in single_splits["val"]}
    )


def test_parse_official_flat_vehide_schema_and_nested_dirs(tmp_path: Path) -> None:
    train_sub = tmp_path / "image" / "image"
    val_sub = tmp_path / "validation" / "validation"
    train_sub.mkdir(parents=True)
    val_sub.mkdir(parents=True)

    t_img = train_sub / "sample_train.jpg"
    v_img = val_sub / "sample_val.jpg"
    Image.new("RGB", (600, 400), color=(210, 210, 210)).save(t_img)
    Image.new("RGB", (600, 400), color=(210, 210, 210)).save(v_img)

    train_json = {
        "sample_train.jpg": {
            "name": "sample_train.jpg",
            "regions": [
                {"all_x": [20, 120, 120, 20], "all_y": [30, 30, 110, 110], "class": "tray_son"},
                {"all_x": [200, 320, 320, 200], "all_y": [40, 40, 160, 160], "class": "be_den"},
            ],
        }
    }
    val_json = {
        "sample_val.jpg": {
            "name": "sample_val.jpg",
            "regions": [
                {"all_x": [50, 150, 150, 50], "all_y": [60, 60, 180, 180], "class": "mat_bo_phan"}
            ],
        }
    }
    (tmp_path / "0Train_via_annos.json").write_text(json.dumps(train_json), encoding="utf-8")
    (tmp_path / "0Val_via_annos.json").write_text(json.dumps(val_json), encoding="utf-8")

    cfg = load_config(WORKSPACE_DIR / "config.yaml")
    mapping = load_class_mapping(WORKSPACE_DIR / "configs" / "class_mapping.json")
    layout = discover_dataset_layout(tmp_path, cfg)

    tr_rec, tr_sum = parse_via_annotations(
        layout.train_annotation_path, layout.image_dirs, layout.dataset_root, mapping
    )
    assert layout.val_annotation_path is not None
    va_rec, va_sum = parse_via_annotations(
        layout.val_annotation_path, layout.image_dirs, layout.dataset_root, mapping
    )

    assert tr_sum.valid_images == 1
    assert va_sum.valid_images == 1
    assert [r.canonical_label for r in tr_rec[0].regions] == ["scratch", "broken_lights"]
    assert [r.canonical_label for r in va_rec[0].regions] == ["lost_parts"]


def test_strict_pixel_decode_catches_truncated_jpeg_and_exports_yolo(tmp_path: Path) -> None:
    import io

    img_dir = tmp_path / "images"
    img_dir.mkdir()
    good_path = img_dir / "good_car.jpg"
    trunc_path = img_dir / "trunc_car.jpg"

    good_img = Image.new("RGB", (640, 480), color=(140, 150, 160))
    good_img.save(good_path, format="JPEG")

    buf = io.BytesIO()
    good_img.save(buf, format="JPEG")
    raw_jpg = buf.getvalue()
    # Keep header (~first 45% bytes) and truncate scan bytes so header verify() misses it
    trunc_path.write_bytes(raw_jpg[: max(64, len(raw_jpg) // 2)])

    payload = {
        "good": {
            "name": "good_car.jpg",
            "regions": [
                {"all_x": [64, 192, 192, 64], "all_y": [48, 48, 144, 144], "class": "tray_son"}
            ],
        },
        "trunc": {
            "name": "trunc_car.jpg",
            "regions": [
                {"all_x": [20, 80, 80, 20], "all_y": [20, 20, 80, 80], "class": "mop_lom"}
            ],
        },
    }
    anno = tmp_path / "0Train_via_annos.json"
    anno.write_text(json.dumps(payload), encoding="utf-8")

    mapping = load_class_mapping(WORKSPACE_DIR / "configs" / "class_mapping.json")
    recs, summary = parse_via_annotations(
        anno, [img_dir], tmp_path, mapping, strict_pixel_check=True
    )
    assert len(recs) == 1
    assert recs[0].filename == "good_car.jpg"
    assert summary.corrupt_images == ["trunc_car.jpg"]

    yolo_dir = tmp_path / "yolo_out"
    data_yaml = export_yolo_dataset(
        {"train": recs, "val": recs},
        mapping,
        yolo_dir,
        copy_images=True,
    )
    assert data_yaml.exists()
    lbl_text = (yolo_dir / "labels" / "train" / "good_car.txt").read_text(encoding="utf-8").strip()
    parts = lbl_text.split()
    assert len(parts) == 5
    assert parts[0] == "0"  # scratch -> yolo_id 0
    assert abs(float(parts[1]) - 0.2) < 1e-4  # (64+192)/2 / 640 = 128/640 = 0.2


def test_load_negative_control_records_filters_overlap_and_corrupt(tmp_path: Path) -> None:
    neg_dir = tmp_path / "neg"
    neg_dir.mkdir()
    Image.new("RGB", (300, 200), color=(90, 95, 100)).save(neg_dir / "clean_ok.jpg")
    Image.new("RGB", (300, 200), color=(90, 95, 100)).save(neg_dir / "dup_in_vehide.jpg")
    (neg_dir / "broken.jpg").write_bytes(b"corrupt")

    recs, audit = load_negative_control_records(
        neg_dir, exclude_filenames={"dup_in_vehide.jpg"}
    )
    assert audit["status"] == "ready"
    assert len(recs) == 1
    assert recs[0].filename == "clean_ok.jpg"
    assert audit["excluded_overlap"] == ["dup_in_vehide.jpg"]
    assert audit["corrupt_images"] == ["broken.jpg"]

