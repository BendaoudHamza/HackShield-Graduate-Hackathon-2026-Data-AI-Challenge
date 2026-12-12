"""The damage model behind a small interface, so the image agent can be tested with a fake detector.

Model: car-damage-yolo11m-ft (https://huggingface.co/shanexf/car-damage-yolo11m-ft), a YOLO11m fine-tuned on CarDD.
It finds 6 damage types and gives each box a score from 0 to 1. It does not say which car part is damaged.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from PIL.Image import Image

DAMAGE_TYPES = ("dent", "scratch", "crack", "shattered_glass", "broken_lamp", "flat_tire")


@dataclass(frozen=True)
class Detection:
    """One damage box: the damage type, the model's score (0 to 1) and the box in pixels (x1, y1, x2, y2)."""

    damage_type: str
    score: float
    box: tuple[float, float, float, float]


class DamageDetector(Protocol):
    """Anything that finds damage boxes in a photo. `name` says which model made the boxes."""

    name: str

    def detect(self, image: Image, min_score: float) -> list[Detection]:
        """Return the boxes scoring at least `min_score`."""
        ...


class YoloDamageDetector:
    """car-damage-yolo11m-ft through Ultralytics. The weights are loaded on first use, then kept in memory, and
    run on the Mac GPU (MPS) when there is one, otherwise on the CPU. Each photo is also read flipped and at two
    smaller sizes (Ultralytics' test-time augmentation): on the pinned photos it found more of the damage, and no
    damage on the undamaged cars (larger input sizes did).
    """

    name = "car-damage-yolo11m-ft"

    def __init__(self, weights: Path) -> None:
        self.weights = weights
        self._model: Any = None

    def detect(self, image: Image, min_score: float) -> list[Detection]:
        """Run the model on one RGB photo and return its boxes, best score first."""
        result = self._load().predict(image, conf=min_score, augment=True, device=_device(), verbose=False)[0]
        boxes = result.boxes
        detections = [
            Detection(damage_type=result.names[int(cls)], score=round(float(score), 4),
                      box=tuple(round(float(v), 1) for v in xyxy))
            for cls, score, xyxy in zip(boxes.cls, boxes.conf, boxes.xyxy, strict=True)
        ]
        return sorted(detections, key=lambda d: d.score, reverse=True)

    def _load(self) -> Any:
        """Load the weights once. Raises FileNotFoundError when the file is missing."""
        if self._model is None:
            if not self.weights.is_file():
                raise FileNotFoundError(f"damage model weights not found: {self.weights}")
            from ultralytics import YOLO  # heavy import (PyTorch): only when the model is really used

            self._model = YOLO(str(self.weights))
        return self._model


def _device() -> str:
    """'mps' on a Mac with Apple silicon, otherwise 'cpu'."""
    import torch

    return "mps" if torch.backends.mps.is_available() else "cpu"
