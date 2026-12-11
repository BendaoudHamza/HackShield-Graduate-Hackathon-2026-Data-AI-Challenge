"""Shared OpenCV image quality gate for vision and OCR agents."""

from __future__ import annotations

import cv2
import numpy as np

from backend.config import get_blur_threshold

MIN_IMAGE_DIMENSION = 64


def evaluate_blur_gate(
    image_bgr: np.ndarray | None,
) -> tuple[bool, float, np.ndarray | None]:
    """Check minimum resolution and Laplacian variance sharpness.

    Returns (passed, blur_score, grayscale_image).
    """
    if image_bgr is None or image_bgr.size == 0:
        return False, 0.0, None
    h, w = image_bgr.shape[:2]
    if w < MIN_IMAGE_DIMENSION or h < MIN_IMAGE_DIMENSION:
        return False, 0.0, None
    gray = (
        cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
        if image_bgr.ndim == 3
        else image_bgr
    )
    blur_score = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    return blur_score >= get_blur_threshold(), blur_score, gray
