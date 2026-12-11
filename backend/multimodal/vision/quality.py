"""Deterministic image-quality checks (OpenCV). Thresholds are env-configurable."""

from __future__ import annotations

from backend.multimodal.common.env import getenv
import os
from dataclasses import asdict, dataclass

import cv2
import numpy as np

MIN_SIDE = int(getenv("MM_IMG_MIN_SIDE", "224"))
# Sharpness = 90th percentile of the Laplacian variance over an 8x8 tile grid @ 1024px.
# A whole-image variance falsely flagged sharp close-ups of smooth panels as blurry
# (9/149 usable VehiDE dev photos). Threshold calibrated on the VehiDE DEV split only:
# sharp photos min 27.7, the same photos blurred (sigma ~4 @ 1024px) max 9.0 -> 15.
BLUR_THRESHOLD = float(getenv("MM_IMG_BLUR_THRESHOLD", "15"))
TILE_GRID = 8
DARK_THRESHOLD = float(getenv("MM_IMG_DARK_THRESHOLD", "35"))
BRIGHT_THRESHOLD = float(getenv("MM_IMG_BRIGHT_THRESHOLD", "235"))
LOW_CONTRAST_THRESHOLD = float(getenv("MM_IMG_LOW_CONTRAST", "12"))


@dataclass
class ImageQuality:
    width: int
    height: int
    sharpness: float
    brightness: float
    contrast: float
    unique_color_ratio: float
    is_illustration: bool
    issues: list[str]

    @property
    def usable(self) -> bool:
        return not any(i in {"too_small", "blurry", "too_dark", "overexposed", "no_content"} for i in self.issues)

    def as_dict(self) -> dict:
        d = asdict(self)
        d["usable"] = self.usable
        return d


def assess(img_rgb: np.ndarray) -> ImageQuality:
    h, w = img_rgb.shape[:2]
    gray = cv2.cvtColor(img_rgb, cv2.COLOR_RGB2GRAY)
    # normalise sharpness to a 1024px long side so the threshold is resolution independent
    scale = 1024 / max(h, w)
    g = cv2.resize(gray, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
    lap = cv2.Laplacian(g, cv2.CV_64F)
    th, tw = max(1, lap.shape[0] // TILE_GRID), max(1, lap.shape[1] // TILE_GRID)
    tiles = [lap[i * th:(i + 1) * th, j * tw:(j + 1) * tw].var()
             for i in range(TILE_GRID) for j in range(TILE_GRID) if lap[i * th:(i + 1) * th, j * tw:(j + 1) * tw].size]
    sharpness = float(np.percentile(tiles, 90)) if tiles else float(lap.var())
    brightness = float(gray.mean())
    contrast = float(gray.std())
    small = cv2.resize(img_rgb, (128, 128), interpolation=cv2.INTER_NEAREST)
    unique = len(np.unique(small.reshape(-1, 3), axis=0)) / (128 * 128)
    # flat-colour drawings (e.g. the synthetic SVGs) have very few distinct colours
    is_illustration = unique < 0.05

    issues: list[str] = []
    if min(h, w) < MIN_SIDE:
        issues.append("too_small")
    if contrast < LOW_CONTRAST_THRESHOLD:
        issues.append("no_content" if contrast < 3 else "low_contrast")
    if sharpness < BLUR_THRESHOLD and "no_content" not in issues:
        issues.append("blurry")
    if brightness < DARK_THRESHOLD:
        issues.append("too_dark")
    if brightness > BRIGHT_THRESHOLD and contrast < 25:
        issues.append("overexposed")
    return ImageQuality(w, h, round(sharpness, 2), round(brightness, 2), round(contrast, 2), round(unique, 4), is_illustration, issues)
