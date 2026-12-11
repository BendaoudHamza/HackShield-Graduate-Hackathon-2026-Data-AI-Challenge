"""Local vision model smoke & operational benchmark for shanexf/car-damage-yolo11m-ft.

Honesty rules enforced by this module:
- Never computes precision, recall, F1, or mAP without independent ground-truth annotations.
- Never modifies the production confidence threshold (0.25).
- Never treats model predictions as ground truth.
- Separates SVG organizer fixture regression from local YOLO11m raster smoke measurements.
"""

from __future__ import annotations

import platform
import tempfile
import time
from pathlib import Path
from typing import Any

import psutil

from vericlaim.agents.image_analysis import (
    DEFAULT_LOCAL_WEIGHTS_PATH,
    DEFAULT_MODEL_REPO_ID,
    DEFAULT_MODEL_REVISION,
    DEFAULT_WEIGHT_FILENAME,
    TARGET_DAMAGE_CLASSES,
    PretrainedCarDamageBackend,
    PretrainedCarDamageConfig,
    SVGFixtureImageBackend,
    clear_pretrained_model_cache,
)

from .metrics import summarize_latencies_ms

REPO_ROOT = Path(__file__).resolve().parents[2]
VEHIDE_DIR = REPO_ROOT / "data" / "vehide"
SAMPLE_CLAIM_DIR = REPO_ROOT / "data" / "sample-claim"


def inspect_local_ground_truth_annotations() -> dict[str, Any]:
    """Check whether any VehiDE or other ground-truth bbox annotations exist locally."""
    vehide_json = list(VEHIDE_DIR.glob("*.json")) if VEHIDE_DIR.exists() else []
    vehide_images: list[Path] = []
    if VEHIDE_DIR.exists():
        for ext in ("*.jpg", "*.jpeg", "*.png", "*.webp"):
            vehide_images.extend(VEHIDE_DIR.rglob(ext))

    return {
        "vehide_directory": str(VEHIDE_DIR.relative_to(REPO_ROOT)),
        "vehide_annotation_files_found": len(vehide_json),
        "vehide_raster_images_found": len(vehide_images),
        "ground_truth_available": len(vehide_json) > 0 and len(vehide_images) > 0,
    }


def _detect_runtime_hardware() -> dict[str, Any]:
    info: dict[str, Any] = {
        "platform": platform.platform(),
        "processor": platform.processor(),
        "python_version": platform.python_version(),
        "torch_version": None,
        "cuda_available": False,
        "cuda_device_name": None,
        "ultralytics_version": None,
        "resolved_inference_device": "cpu",
    }
    try:
        import torch

        info["torch_version"] = str(torch.__version__)
        cuda_ok = bool(torch.cuda.is_available())
        info["cuda_available"] = cuda_ok
        if cuda_ok:
            info["cuda_device_name"] = str(torch.cuda.get_device_name(0))
            info["resolved_inference_device"] = "cuda:0"
    except Exception as exc:  # noqa: BLE001
        info["torch_import_error"] = str(exc)

    try:
        import ultralytics

        info["ultralytics_version"] = str(ultralytics.__version__)
    except Exception as exc:  # noqa: BLE001
        info["ultralytics_import_error"] = str(exc)

    return info


def evaluate_svg_fixtures(*, repeats: int = 10) -> dict[str, Any]:
    """Measure deterministic SVG organizer fixture backend separately from YOLO."""
    backend = SVGFixtureImageBackend()
    svg_files = sorted(SAMPLE_CLAIM_DIR.glob("*.svg"))
    items: list[dict[str, Any]] = []
    all_latencies: list[float] = []

    for svg_path in svg_files:
        lats: list[float] = []
        out = None
        for _ in range(repeats):
            t0 = time.perf_counter()
            out = backend.analyze(svg_path, source_ref=svg_path.name)
            lats.append((time.perf_counter() - t0) * 1000.0)
        assert out is not None
        all_latencies.extend(lats)
        items.append(
            {
                "filename": svg_path.name,
                "status": out.status,
                "detected_damage": out.detected_damage,
                "damage_type": out.damage_type,
                "vehicle_zone": out.vehicle_zone,
                "severity": out.severity,
                "confidence": out.confidence,
                "latency_ms": summarize_latencies_ms(lats),
            }
        )

    return {
        "evaluation_type": "controlled_synthetic_svg_fixtures",
        "backend": backend.model_name,
        "repeats_per_fixture": repeats,
        "fixtures_evaluated": len(items),
        "all_runs_latency_ms": summarize_latencies_ms(all_latencies),
        "fixtures": items,
    }


def evaluate_pretrained_vision_model(
    *,
    image_specs: list[dict[str, str]] | None = None,
    warm_repeats: int = 5,
    weights_path: Path | None = None,
) -> dict[str, Any]:
    """Run honest vision evaluation: marks GT metrics not_evaluated and runs local smoke/latency."""
    gt_check = inspect_local_ground_truth_annotations()
    hardware = _detect_runtime_hardware()
    resolved_weights = weights_path or DEFAULT_LOCAL_WEIGHTS_PATH
    weights_present = resolved_weights.is_file()

    # Always mark statistical object-detection metrics not_evaluated unless local GT exists.
    quantitative_gt: dict[str, Any] = {
        "status": "not_evaluated" if not gt_check["ground_truth_available"] else "available",
        "reason": (
            "Not evaluated — no independent ground-truth bounding-box annotations exist locally "
            "(data/vehide/ contains only README.md; 0 images and 0 annotation JSON files)."
        ),
        "metrics": {
            "precision": "Not evaluated — no independent ground-truth annotations",
            "recall": "Not evaluated — no independent ground-truth annotations",
            "f1_score": "Not evaluated — no independent ground-truth annotations",
            "mAP_50": "Not evaluated — no independent ground-truth annotations",
            "mAP_50_95": "Not evaluated — no independent ground-truth annotations",
            "per_class_precision_recall": "Not evaluated — no independent ground-truth annotations",
            "confusion_matrix": "Not evaluated — no independent ground-truth annotations",
        },
    }

    svg_eval = evaluate_svg_fixtures(repeats=10)

    # Error-handling checks (offline, no network, no threshold modification)
    error_handling: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="vericlaim_eval_vis_err_") as tmp_dir:
        tmp = Path(tmp_dir)

        # 1. Missing model weights
        missing_backend = PretrainedCarDamageBackend(
            PretrainedCarDamageConfig(model_path=tmp / "nonexistent_weights.pt")
        )
        valid_dummy = tmp / "dummy.jpg"
        from PIL import Image

        Image.new("RGB", (64, 64), color=(128, 128, 128)).save(valid_dummy, "JPEG")
        out_missing = missing_backend.analyze(valid_dummy, source_ref="dummy.jpg")
        error_handling.append(
            {
                "case_id": "missing_model_weights",
                "expected_status": "failed",
                "actual_status": out_missing.status,
                "handled_honestly": out_missing.status == "failed" and out_missing.detected_damage is None,
                "error_message": out_missing.error_message,
            }
        )

        # 2. Corrupt raster image (note: ultralytics is already imported in-process above)
        corrupt_jpg = tmp / "corrupt.jpg"
        corrupt_jpg.write_bytes(b"NOT_A_VALID_JPEG_STREAM")
        backend_for_err = PretrainedCarDamageBackend(
            PretrainedCarDamageConfig(model_path=resolved_weights)
        )
        try:
            out_corrupt = backend_for_err.analyze(corrupt_jpg, source_ref="corrupt.jpg")
            error_handling.append(
                {
                    "case_id": "corrupt_jpeg_image_post_ultralytics_import",
                    "expected_status": "failed",
                    "actual_status": out_corrupt.status,
                    "handled_honestly": (
                        out_corrupt.status == "failed" and out_corrupt.detected_damage is None
                    ),
                    "error_message": out_corrupt.error_message,
                }
            )
        except Exception as exc:  # noqa: BLE001 — record genuine runtime edge case honestly
            error_handling.append(
                {
                    "case_id": "corrupt_jpeg_image_post_ultralytics_import",
                    "expected_status": "failed",
                    "actual_status": f"unhandled_exception:{type(exc).__name__}",
                    "handled_honestly": False,
                    "error_message": str(exc),
                    "note": (
                        "Genuine runtime edge case: once ultralytics is imported in-process, "
                        "ultralytics.utils.patches.image_open monkey-patches PIL.Image.open and "
                        "raises ModuleNotFoundError('pi_heif') instead of PIL.UnidentifiedImageError "
                        "on corrupt JPEGs."
                    ),
                }
            )

        # 3. Unsupported image format (.bmp)
        bmp_path = tmp / "unsupported.bmp"
        Image.new("RGB", (64, 64), color=(128, 128, 128)).save(bmp_path, "BMP")
        out_unsupported = backend_for_err.analyze(bmp_path, source_ref="unsupported.bmp")
        error_handling.append(
            {
                "case_id": "unsupported_bmp_image",
                "expected_status": "unsupported",
                "actual_status": out_unsupported.status,
                "handled_honestly": (
                    out_unsupported.status == "unsupported"
                    and out_unsupported.detected_damage is None
                ),
                "error_message": out_unsupported.error_message,
            }
        )

    smoke_results: dict[str, Any] = {
        "evaluation_type": "local_smoke_and_latency_observation",
        "weights_present": weights_present,
        "weights_path": str(resolved_weights.relative_to(REPO_ROOT))
        if resolved_weights.is_relative_to(REPO_ROOT)
        else str(resolved_weights),
        "weights_size_bytes": resolved_weights.stat().st_size if weights_present else None,
        "confidence_threshold": PretrainedCarDamageConfig().confidence_threshold,
        "imgsz": PretrainedCarDamageConfig().imgsz,
        "executed": False,
        "cold_model_load_ms": None,
        "rss_before_load_mb": None,
        "rss_after_load_mb": None,
        "rss_load_delta_mb": None,
        "images": [],
        "all_warm_inference_latency_ms": summarize_latencies_ms([]),
    }

    valid_specs = [
        spec for spec in (image_specs or []) if spec.get("path") and Path(spec["path"]).is_file()
    ]

    if weights_present and valid_specs:
        clear_pretrained_model_cache()
        process = psutil.Process()
        rss_before_mb = process.memory_info().rss / (1024 * 1024)

        config = PretrainedCarDamageConfig(model_path=resolved_weights)
        backend = PretrainedCarDamageBackend(config)

        # Measure pure cold model load separately from inference
        t_load0 = time.perf_counter()
        _model, device, _loaded_weights = backend._get_or_load_model()  # noqa: SLF001 — explicit cold-start measurement
        cold_load_ms = (time.perf_counter() - t_load0) * 1000.0
        rss_after_load_mb = process.memory_info().rss / (1024 * 1024)

        smoke_results["executed"] = True
        smoke_results["inference_device"] = device
        smoke_results["cold_model_load_ms"] = round(cold_load_ms, 3)
        smoke_results["rss_before_load_mb"] = round(rss_before_mb, 2)
        smoke_results["rss_after_load_mb"] = round(rss_after_load_mb, 2)
        smoke_results["rss_load_delta_mb"] = round(rss_after_load_mb - rss_before_mb, 2)

        all_warm_latencies: list[float] = []
        image_observations: list[dict[str, Any]] = []

        for spec in valid_specs:
            img_path = Path(spec["path"])
            label = spec.get("label", img_path.name)
            expected_kind = spec.get("expected_kind", "unlabeled")
            source_license = spec.get("source_license", "unspecified")

            # First inference on this image (includes any lazy warmup on the first call)
            t0 = time.perf_counter()
            first_out = backend.analyze(img_path, source_ref=img_path.name)
            first_call_ms = (time.perf_counter() - t0) * 1000.0

            warm_lats: list[float] = []
            for _ in range(warm_repeats):
                tw0 = time.perf_counter()
                _ = backend.analyze(img_path, source_ref=img_path.name)
                warm_lats.append((time.perf_counter() - tw0) * 1000.0)
            all_warm_latencies.extend(warm_lats)

            boxes = [
                {
                    "label": b.label,
                    "confidence": round(float(b.confidence), 4),
                    "bbox_xyxy_px": [
                        round(float(b.x_min), 2),
                        round(float(b.y_min), 2),
                        round(float(b.x_max), 2),
                        round(float(b.y_max), 2),
                    ],
                }
                for b in first_out.bounding_boxes
            ]

            image_observations.append(
                {
                    "label": label,
                    "filename": img_path.name,
                    "expected_kind": expected_kind,
                    "source_license": source_license,
                    "status": first_out.status,
                    "detected_damage": first_out.detected_damage,
                    "top_damage_type": first_out.damage_type,
                    "vehicle_zone": first_out.vehicle_zone,
                    "severity": first_out.severity,
                    "top_confidence_uncalibrated": round(float(first_out.confidence), 4),
                    "detection_count": len(boxes),
                    "detections": boxes,
                    "first_call_latency_ms": round(first_call_ms, 3),
                    "warm_latency_ms": summarize_latencies_ms(warm_lats),
                    "warnings": first_out.warnings,
                    "is_clean_image_false_positive": (
                        expected_kind == "clean_vehicle" and len(boxes) > 0
                    ),
                }
            )

        smoke_results["images"] = image_observations
        smoke_results["all_warm_inference_latency_ms"] = summarize_latencies_ms(all_warm_latencies)
        rss_after_infer_mb = process.memory_info().rss / (1024 * 1024)
        smoke_results["rss_after_inference_mb"] = round(rss_after_infer_mb, 2)

    return {
        "model_repo_id": DEFAULT_MODEL_REPO_ID,
        "model_revision": DEFAULT_MODEL_REVISION,
        "weight_filename": DEFAULT_WEIGHT_FILENAME,
        "target_classes": list(TARGET_DAMAGE_CLASSES),
        "hardware_runtime": hardware,
        "ground_truth_inventory": gt_check,
        "quantitative_ground_truth_evaluation": quantitative_gt,
        "local_smoke_benchmark": smoke_results,
        "error_handling_checks": {
            "handled_honestly": sum(1 for e in error_handling if e["handled_honestly"]),
            "total": len(error_handling),
            "cases": error_handling,
        },
        "svg_fixture_regression": svg_eval,
    }
