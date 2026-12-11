"""Deterministic OpenCV baseline for damage localisation.

SCOPE (documented limitation): this baseline only runs on flat-colour
illustrations (quality.is_illustration), where damage is drawn as a saturated
warm-coloured region. It is NOT a damage detector for real photographs: on
photos a red car would trigger it, so it is disabled there and the VLM /
learned detector is used instead.

It produces real pixel masks, bounding boxes and an area-ratio severity.
"""

from __future__ import annotations

from backend.multimodal.common.env import getenv
import os
from dataclasses import dataclass, field

import cv2
import numpy as np

MIN_REGION_FRAC = 0.002  # of image area
# Severity thresholds on damaged-area / vehicle-area. Provisional a-priori values,
# fixed BEFORE looking at any expected label; to be recalibrated on a VehiDE dev split.
SEV_MINOR_MAX = float(getenv("MM_SEV_MINOR_MAX", "0.03"))
SEV_MODERATE_MAX = float(getenv("MM_SEV_MODERATE_MAX", "0.15"))


@dataclass
class Region:
    bbox: list[float]  # normalised [x0, y0, x1, y1]
    polygon: list[list[float]]  # normalised contour points
    area_px: int
    area_ratio_vehicle: float
    severity: str
    mean_hsv: list[float]
    position_hint: str


@dataclass
class DetectorResult:
    applicable: bool
    reason: str = ""
    vehicle_bbox: list[float] | None = None
    vehicle_area_px: int = 0
    regions: list[Region] = field(default_factory=list)


def severity_from_ratio(ratio: float) -> str:
    if ratio <= 0:
        return "none"
    if ratio < SEV_MINOR_MAX:
        return "minor"
    if ratio < SEV_MODERATE_MAX:
        return "moderate"
    return "severe"


def _vehicle_mask(img: np.ndarray) -> np.ndarray:
    """Foreground = pixels whose colour differs from the dominant border colours."""
    h, w = img.shape[:2]
    border = np.concatenate([img[0, :], img[-1, :], img[:, 0], img[:, -1]]).reshape(-1, 3)
    colors, counts = np.unique(border, axis=0, return_counts=True)
    bg = colors[np.argsort(counts)[::-1][:3]]
    diff = np.min(np.stack([np.abs(img.astype(int) - c).sum(axis=2) for c in bg]), axis=0)
    fg = (diff > 30).astype(np.uint8) * 255
    fg = cv2.morphologyEx(fg, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    n, labels, stats, _ = cv2.connectedComponentsWithStats(fg)
    if n <= 1:
        return np.zeros((h, w), np.uint8)
    largest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    mask = (labels == largest).astype(np.uint8) * 255
    # fill holes (windows etc. belong to the vehicle)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    filled = np.zeros_like(mask)
    cv2.drawContours(filled, contours, -1, 255, thickness=cv2.FILLED)
    return filled


def _position_hint(cx: float, cy: float, vb: list[float]) -> str:
    x0, y0, x1, y1 = vb
    rx = (cx - x0) / max(1e-6, x1 - x0)
    ry = (cy - y0) / max(1e-6, y1 - y0)
    horiz = "tiers gauche" if rx < 1 / 3 else ("tiers central" if rx < 2 / 3 else "tiers droit")
    vert = "moitie haute" if ry < 0.5 else "moitie basse"
    return f"{horiz} de l'image du véhicule, {vert}"


def detect(img_rgb: np.ndarray, is_illustration: bool) -> DetectorResult:
    if not is_illustration:
        return DetectorResult(applicable=False, reason="photo reelle: heuristique couleur desactivee")
    h, w = img_rgb.shape[:2]
    vmask = _vehicle_mask(img_rgb)
    v_area = int((vmask > 0).sum())
    if v_area < 0.05 * h * w:
        return DetectorResult(applicable=False, reason="aucun véhicule identifiable (hors domaine ?)")
    ys, xs = np.nonzero(vmask)
    vb = [float(xs.min() / w), float(ys.min() / h), float(xs.max() / w), float(ys.max() / h)]

    hsv = cv2.cvtColor(img_rgb, cv2.COLOR_RGB2HSV)
    hue, sat, val = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    warm = ((hue <= 12) | (hue >= 165)) & (sat >= 90) & (val >= 70)  # OpenCV hue in [0,180)
    damage = (warm & (vmask > 0)).astype(np.uint8) * 255
    damage = cv2.morphologyEx(damage, cv2.MORPH_CLOSE, np.ones((25, 25), np.uint8))
    # fill the outline so markings drawn as hatched borders become one region
    contours, _ = cv2.findContours(damage, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    regions: list[Region] = []
    for c in contours:
        region_mask = np.zeros((h, w), np.uint8)
        cv2.drawContours(region_mask, [c], -1, 255, thickness=cv2.FILLED)
        area = int((region_mask > 0).sum())
        if area < MIN_REGION_FRAC * h * w:
            continue
        x, y, bw, bh = cv2.boundingRect(c)
        ratio = area / v_area
        approx = cv2.approxPolyDP(c, 2.0, True).reshape(-1, 2)
        m = cv2.mean(hsv, mask=region_mask)[:3]
        regions.append(
            Region(
                bbox=[round(x / w, 4), round(y / h, 4), round((x + bw) / w, 4), round((y + bh) / h, 4)],
                polygon=[[round(float(px) / w, 4), round(float(py) / h, 4)] for px, py in approx],
                area_px=area,
                area_ratio_vehicle=round(float(ratio), 4),
                severity=severity_from_ratio(ratio),
                mean_hsv=[round(float(v), 1) for v in m],
                position_hint=_position_hint((x + bw / 2) / w, (y + bh / 2) / h, vb),
            )
        )
    regions.sort(key=lambda r: r.area_px, reverse=True)
    return DetectorResult(applicable=True, vehicle_bbox=[round(v, 4) for v in vb], vehicle_area_px=v_area, regions=regions)
