"""Standalone ONNX vehicle damage vision inference, hashing, and calibration helpers."""

from vericlaim.vision.hashing import (
    compute_image_hashes,
    compute_phash64,
    compute_sha256_bytes,
    compute_sha256_file,
    hamming_distance_hex,
)
from vericlaim.vision.thresholds import (
    VisionDetection,
    VisionThresholdConfig,
    classify_support_and_severity,
    load_vision_thresholds,
)
from vericlaim.vision.yolo_onnx import (
    VisionModelIntegrityError,
    VisionPrediction,
    YoloOnnxDamagePredictor,
    get_cached_predictor,
)

__all__ = [
    "VisionDetection",
    "VisionModelIntegrityError",
    "VisionPrediction",
    "VisionThresholdConfig",
    "YoloOnnxDamagePredictor",
    "classify_support_and_severity",
    "compute_image_hashes",
    "compute_phash64",
    "compute_sha256_bytes",
    "compute_sha256_file",
    "get_cached_predictor",
    "hamming_distance_hex",
    "load_vision_thresholds",
]
