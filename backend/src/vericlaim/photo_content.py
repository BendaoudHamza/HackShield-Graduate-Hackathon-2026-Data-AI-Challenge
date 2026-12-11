"""Is the photo what its slot asks for? A whole car, damage, a readable number plate.

The size and brightness checks (intake.check_file) cannot tell a car from a screenshot of a web page. This looks
at the content with the two image models already used by the image agent:

- whole car      the parts model must find at least 3 different car parts (doors, wheels, bumper...)
- damage         the damage model must find damage; or else at least a car part (then: "we can't see damage")
- number plate   the parts model must find a licence plate, big and sharp enough to be read

Plate reading: no OCR engine is installed in this project, so "readable" means the plate is found, is at least
PLATE_MIN_WIDTH pixels wide and is sharp (variance of the Laplacian). If an OCR engine is added later, it plugs in
as `PlateReader`.

The answer is (ok, code). `code` is stable (the portal translates it); `None` with ok=True means no opinion: the
models could not run, so the photo is not blocked for a problem of ours.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

import numpy as np
from PIL import Image

log = logging.getLogger(__name__)

PHOTO_SLOTS = ("damage_closeup", "whole_car", "number_plate")
MIN_CAR_PARTS = 3  # different parts for "a car is in the photo"
PART_SCORE = 0.35
DAMAGE_SCORE = 0.25  # same as the image agent's "possible damage"
PLATE_SCORE = 0.35
PLATE_MIN_WIDTH = 90  # pixels, in the photo as sent
PLATE_MIN_SHARPNESS = 60.0  # variance of the Laplacian of the plate crop (grey levels)

NOTES = {
    "car_found": "Looks good: we can see the car.",
    "damage_found": "Looks good: we can see the damage.",
    "plate_found": "Looks good: the plate can be read.",
    "no_car": "We can't see a car in this photo. Take it again with the car in the frame.",
    "no_damage": "We can't see damage in this photo. Get closer to the damaged part.",
    "no_plate": "We can't see a number plate in this photo. Take it again, facing the plate.",
    "plate_unreadable": "The plate is too small or blurred to read. Get closer and hold still.",
}


@dataclass(frozen=True)
class Part:
    """One car part found by the parts model."""

    name: str
    score: float
    box: tuple[float, float, float, float]


class PartsFinder(Protocol):
    def parts(self, image: Image.Image) -> list[Part]: ...


class DamageFinder(Protocol):
    def detect(self, image: Image.Image, min_score: float) -> list: ...


@dataclass(frozen=True)
class Models:
    parts: PartsFinder
    damage: DamageFinder


def sharpness(image: Image.Image) -> float:
    """Variance of the Laplacian of the grey image: low for a blurred picture."""
    grey = np.asarray(image.convert("L"), dtype=np.float32)
    if grey.shape[0] < 3 or grey.shape[1] < 3:
        return 0.0
    lap = (grey[1:-1, :-2] + grey[1:-1, 2:] + grey[:-2, 1:-1] + grey[2:, 1:-1] - 4 * grey[1:-1, 1:-1])
    return float(lap.var())


def judge(slot: str, image: Image.Image, models: Models) -> tuple[bool, str]:
    """Look at one photo for its slot. Returns (ok, code)."""
    parts = [p for p in models.parts.parts(image) if p.score >= PART_SCORE]
    car_parts = {p.name for p in parts if p.name != "license-plate"}
    if slot == "whole_car":
        return (True, "car_found") if len(car_parts) >= MIN_CAR_PARTS else (False, "no_car")
    if slot == "damage_closeup":
        if models.damage.detect(image, DAMAGE_SCORE):
            return True, "damage_found"
        return (False, "no_damage") if car_parts else (False, "no_car")
    if slot == "number_plate":
        plates = sorted((p for p in parts if p.name == "license-plate" and p.score >= PLATE_SCORE),
                        key=lambda p: p.score, reverse=True)
        if not plates:
            return False, "no_plate"
        x1, y1, x2, y2 = plates[0].box
        crop = image.crop((int(x1), int(y1), int(x2), int(y2)))
        if x2 - x1 < PLATE_MIN_WIDTH or sharpness(crop) < PLATE_MIN_SHARPNESS:
            return False, "plate_unreadable"
        return True, "plate_found"
    return True, ""


_models: Callable[[], Models] | None = None


def use_models(factory: Callable[[], Models] | None) -> None:
    """Set where the models come from (tests give fakes; None goes back to the real YOLO models)."""
    global _models
    _models = factory


def _real_models() -> Models:
    from vericlaim.orchestrator import image_models  # loads YOLO once for the whole process

    detector, locator = image_models()
    return Models(parts=locator, damage=detector)


def inspect(slot: str, image: Image.Image) -> tuple[bool, str | None]:
    """judge() with the configured models. A model that cannot run gives (True, None): no opinion."""
    if slot not in PHOTO_SLOTS:
        return True, None
    try:
        return judge(slot, image, (_models or _real_models)())
    except Exception as e:  # noqa: BLE001 - a broken model must not block the customer
        log.warning("photo content check skipped: %s", e)
        return True, None
