"""The parts model behind a small interface: which car panel each damage box is on, and on which side.

Model: car-parts-segmentation-m (https://huggingface.co/mitbersh/car-parts-segmentation-m), a YOLO26m trained on
the Humans in the Loop car-parts photos (many of damaged cars). It outlines 21 exterior panels (front-bumper,
fender, front-door, headlight, trunk...), and names the side of the 12 paired ones: left_fender, right_headlight.
Left and right are the car's own, as seen from the driver's seat.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from vericlaim.agents.detector import _device

if TYPE_CHECKING:
    import numpy as np
    from PIL.Image import Image

Box = tuple[float, float, float, float]


@dataclass(frozen=True)
class PanelHit:
    """The panel under a damage box: its name, its side ("left", "right", or None for a panel that has no pair,
    such as the hood), the share of the box it covers (0 to 1) and the model's score for the panel outline.
    """

    panel: str
    side: str | None
    share: float
    score: float


class PanelLocator(Protocol):
    """Anything that tells which panel each damage box is on. `name` says which model outlined the panels."""

    name: str

    def locate(self, image: Image, boxes: list[Box]) -> list[PanelHit | None]:
        """For each box, the panel covering the largest share of it, or None when no panel touches it."""
        ...


class YoloPanelLocator:
    """car-parts-segmentation-m through Ultralytics, loaded on first use like the damage model."""

    name = "car-parts-segmentation-m"

    def __init__(self, weights: Path) -> None:
        self.weights = weights
        self._model: Any = None

    def locate(self, image: Image, boxes: list[Box]) -> list[PanelHit | None]:
        """Outline the panels of one RGB photo, then find the panel under each box. The settings are the model's
        own (its parts_inference_config.json): 896 px, score 0.25, IoU 0.7, masks at the photo's size.
        """
        result = self._load().predict(image, imgsz=896, conf=0.25, iou=0.7, retina_masks=True, device=_device(),
                                      verbose=False)[0]
        if result.masks is None:
            return [None] * len(boxes)
        masks = result.masks.data.cpu().numpy() > 0.5
        names = [result.names[int(cls)] for cls in result.boxes.cls]
        scores = [float(score) for score in result.boxes.conf]
        return [panel_under(box, masks, names, scores) for box in boxes]

    def parts(self, image: Image) -> list:
        """Every car part the model outlines in the photo (name, score, box), for the photo content check."""
        from vericlaim.photo_content import Part

        result = self._load().predict(image, imgsz=896, conf=0.25, iou=0.7, device=_device(), verbose=False)[0]
        return [Part(name=result.names[int(cls)], score=float(score), box=tuple(float(v) for v in xyxy))
                for cls, score, xyxy in zip(result.boxes.cls, result.boxes.conf, result.boxes.xyxy, strict=True)]

    def _load(self) -> Any:
        """Load the weights once. Raises FileNotFoundError when the file is missing."""
        if self._model is None:
            if not self.weights.is_file():
                raise FileNotFoundError(f"panel model weights not found: {self.weights}")
            from ultralytics import YOLO

            self._model = YOLO(str(self.weights))
        return self._model


def panel_under(box: Box, masks: np.ndarray, names: list[str], scores: list[float]) -> PanelHit | None:
    """The panel whose outline covers the largest share of the box. `masks` holds one outline per panel, at the
    photo's size in pixels, like the box. A name such as "left_fender" gives the panel "fender" on the left side.
    """
    x1, y1, x2, y2 = (round(v) for v in box)
    area = max(1, (x2 - x1) * (y2 - y1))
    best = None
    for mask, name, score in zip(masks, names, scores, strict=True):
        share = float(mask[y1:y2, x1:x2].sum()) / area
        if share > 0 and (best is None or share > best.share):
            side, _, panel = name.rpartition("_")
            best = PanelHit(panel=panel, side=side or None, share=round(share, 3), score=round(score, 4))
    return best
