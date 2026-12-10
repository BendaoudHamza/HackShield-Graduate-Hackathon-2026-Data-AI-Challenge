"""Tests for workspace configs, metrics, VeriClaim integration payload, and Colab notebook."""

from __future__ import annotations

import ast
import importlib
import re
import sys
from pathlib import Path

import nbformat
import numpy as np

WORKSPACE_DIR = Path(__file__).resolve().parents[1]
if str(WORKSPACE_DIR) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_DIR))

from src.evaluate import (  # noqa: E402
    calibrate_confidence_threshold,
    compute_detection_confusion_matrix,
    compute_voc_map_50,
)
from src.inference import detections_to_vericlaim_payload  # noqa: E402
from src.utils import (  # noqa: E402
    backup_checkpoint_verified,
    configure_cpu_environment,
    estimate_epoch_seconds,
    get_id_to_class_name,
    load_class_mapping,
    load_config,
    preserve_existing_checkpoints,
    resolve_training_profile,
)


def test_configs_and_module_imports_work_cpu_only() -> None:
    cfg = load_config(WORKSPACE_DIR / "config.yaml")
    mapping = load_class_mapping(WORKSPACE_DIR / "configs" / "class_mapping.json")

    assert cfg["dataset"]["default_root_colab"] == "data/VehiDE"
    assert cfg["model"]["family"] == "yolo11"
    assert cfg["model"]["architecture"] == "yolo11s"
    assert cfg["model"]["cpu_fallback_architecture"] == "yolo11n"
    assert cfg["preprocessing"]["image_size"] == 640

    gpu_profile = resolve_training_profile(
        cfg, hardware={"device": "cuda:0", "cuda_available": True}
    )
    assert gpu_profile["mode"] == "gpu_primary"
    assert gpu_profile["architecture"] == "yolo11s"
    assert gpu_profile["image_size"] == 640

    cpu_profile = resolve_training_profile(
        cfg, hardware={"device": "cpu", "cuda_available": False}
    )
    assert cpu_profile["mode"] == "cpu_fallback"
    assert cpu_profile["architecture"] == "yolo11n"
    assert cpu_profile["image_size"] == 416

    id_map = get_id_to_class_name(mapping)
    assert id_map[0] == "background"
    assert len(mapping["classes"]) == 7

    for mod_name in (
        "src.utils",
        "src.preprocessing",
        "src.dataset",
        "src.model",
        "src.train",
        "src.evaluate",
        "src.inference",
    ):
        importlib.import_module(mod_name)

    cpu_info = configure_cpu_environment(num_threads=2)
    assert cpu_info["device"] == "cpu"
    assert cpu_info["cuda_visible_devices"] == ""
    assert cpu_info["num_threads"] == 2


def test_voc_map_50_and_vericlaim_severity_bridge() -> None:
    mapping = load_class_mapping(WORKSPACE_DIR / "configs" / "class_mapping.json")
    id_map = get_id_to_class_name(mapping)

    preds = [
        {
            "boxes": np.array([[10.0, 10.0, 110.0, 110.0]], dtype=np.float32),
            "labels": np.array([2], dtype=np.int64),
            "scores": np.array([0.85], dtype=np.float32),
        }
    ]
    targets = [
        {
            "boxes": np.array([[10.0, 10.0, 110.0, 110.0]], dtype=np.float32),
            "labels": np.array([2], dtype=np.int64),
        }
    ]
    res = compute_voc_map_50(preds, targets, class_ids=[1, 2], id_to_name=id_map)
    assert res["map_50"] == 1.0
    assert res["per_class"]["dent"]["precision"] == 1.0
    assert res["per_class"]["dent"]["recall"] == 1.0

    # Clean car payload
    none_payload = detections_to_vericlaim_payload(
        [], image_width=1000, image_height=1000, mapping=mapping
    )
    assert none_payload["damage_detected"] is False
    assert none_payload["severity"] == "none"

    # Minor scratch payload (<3% area, low-severity class)
    minor_payload = detections_to_vericlaim_payload(
        [
            {
                "class_id": 1,
                "damage_type": "scratch",
                "confidence": 0.81,
                "bbox_xyxy": [0, 0, 100, 100],
            }
        ],
        image_width=1000,
        image_height=1000,
        mapping=mapping,
    )
    assert minor_payload["damage_detected"] is True
    assert minor_payload["severity"] == "minor"
    assert minor_payload["zone"] == "undetermined"

    # Severe broken_glass payload (>=3% area on critical defect)
    severe_payload = detections_to_vericlaim_payload(
        [
            {
                "class_id": 3,
                "damage_type": "broken_glass",
                "confidence": 0.92,
                "bbox_xyxy": [0, 0, 250, 200],
            }
        ],
        image_width=1000,
        image_height=1000,
        mapping=mapping,
    )
    assert severe_payload["damage_detected"] is True
    assert severe_payload["severity"] == "severe"


def test_estimate_epoch_seconds_uses_measured_values() -> None:
    est = estimate_epoch_seconds(measured_batch_seconds=1.5, total_batches=20, epochs=4)
    assert est["seconds_per_epoch"] == 30.0
    assert est["total_seconds"] == 120.0
    assert est["total_minutes"] == 2.0


def test_colab_notebook_structure_syntax_and_manual_guards() -> None:
    nb_path = WORKSPACE_DIR / "Nexora_Model_Training.ipynb"
    nb = nbformat.read(str(nb_path), as_version=4)
    nbformat.validate(nb)

    md_headings: list[int] = []
    code_joined = []
    for cell in nb.cells:
        if cell.cell_type == "markdown":
            for match in re.finditer(r"^##\s+(\d+)\.\s+", cell.source, flags=re.MULTILINE):
                md_headings.append(int(match.group(1)))
        elif cell.cell_type == "code":
            ast.parse(cell.source)
            code_joined.append(cell.source)

    assert md_headings == list(range(1, 21))
    full_code = "\n".join(code_joined)
    assert full_code.count("RUN_FULL_TRAINING = False") == 1
    assert "USE_SYNTHETIC_SMOKE_FIXTURE = False" in full_code
    assert 'DEFAULT_DATA_REL = cfg["dataset"]["default_root_colab"]' in full_code
    assert "DATASET_ROOT = str((WORKSPACE_DIR / DEFAULT_DATA_REL).resolve())" in full_code


def test_checkpoint_backup_verification_and_idempotency(tmp_path: Path) -> None:
    ckpt_dir = tmp_path / "checkpoints"
    ckpt_dir.mkdir()
    orig = ckpt_dir / "best_checkpoint.pt"
    orig.write_bytes(b"fake-pytorch-checkpoint-bytes-v1")

    rec1 = backup_checkpoint_verified(orig)
    assert rec1 is not None
    assert rec1["verified"] is True
    assert Path(rec1["backup"]).exists()

    # Calling preserve_existing_checkpoints a second time reuses the identical SHA-256 backup
    rec_list = preserve_existing_checkpoints(ckpt_dir)
    assert len(rec_list) == 1
    assert rec_list[0]["sha256"] == rec1["sha256"]
    assert rec_list[0]["reused_existing"] is True


def test_confusion_matrix_and_threshold_calibration() -> None:
    mapping = load_class_mapping(WORKSPACE_DIR / "configs" / "class_mapping.json")
    id_map = get_id_to_class_name(mapping)
    cids = [int(c["id"]) for c in mapping["classes"]]

    preds = [
        {
            "boxes": np.array([[10, 10, 100, 100], [200, 200, 260, 260]], dtype=np.float32),
            "labels": np.array([1, 2], dtype=np.int64),
            "scores": np.array([0.85, 0.22], dtype=np.float32),
        }
    ]
    tgts = [
        {
            "boxes": np.array([[10, 10, 100, 100]], dtype=np.float32),
            "labels": np.array([1], dtype=np.int64),
        }
    ]

    cal = calibrate_confidence_threshold(
        preds, tgts, candidates=[0.15, 0.35], class_ids=cids, id_to_name=id_map
    )
    assert cal["selected_threshold"] == 0.35
    assert cal["best_val_micro_f1"] == 1.0

    cm = compute_detection_confusion_matrix(
        preds, tgts, class_ids=cids, id_to_name=id_map, score_threshold=0.35
    )
    assert cm["exact_class_and_loc_tp"] == 1
    assert cm["total_gt_boxes"] == 1
    assert cm["total_pred_boxes"] == 1

