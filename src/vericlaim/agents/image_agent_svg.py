"""Vector-drawing assessor: parse synthetic vehicle views.

The demonstration images are SVG drawings with meaningful structure: printed labels
(``title``, ``desc``, ``text``) and geometric shapes whose fill colours encode vehicle
parts and damage. This module turns a drawing into a structured
:class:`VehicleDrawing` — canvas size, view orientation, labelled text and shapes with
bounding boxes — leaving damage interpretation to the upper layers.

Bounding boxes of ``path`` elements are approximated from their absolute coordinate
pairs, which is sufficient at the zone granularity used here. CSS transforms are not
interpreted; the shipped drawings do not use them.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from enum import Enum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from vericlaim.agents.common import fold_text

_SVG_NS = "{http://www.w3.org/2000/svg}"
_NUMBER_RE = re.compile(r"-?\d+(?:\.\d+)?")
_SHAPE_TAGS = frozenset({"rect", "circle", "ellipse", "path", "polygon", "polyline"})

_VIEW_MARKERS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("side", ("vue de cote", "vu de cote", "vue laterale", "vue de profil", "lateral")),
    ("front", ("vue avant", "vu de face", "vue de face", "front view")),
    ("rear", ("vue arriere", "vu de l'arriere", "rear view")),
)


class VehicleViewKind(str, Enum):
    """The orientation of the photographed / drawn vehicle."""

    SIDE = "side"
    FRONT = "front"
    REAR = "rear"
    UNKNOWN = "unknown"


class BBox(BaseModel):
    """An axis-aligned bounding box in canvas coordinates."""

    model_config = ConfigDict(extra="forbid")

    x: float
    y: float
    width: float
    height: float

    @property
    def area(self) -> float:
        return max(self.width, 0.0) * max(self.height, 0.0)

    @property
    def center(self) -> tuple[float, float]:
        return (self.x + self.width / 2.0, self.y + self.height / 2.0)


class SvgShape(BaseModel):
    """A graphical shape with the properties the assessor relies on."""

    model_config = ConfigDict(extra="forbid")

    tag: str
    fill: str | None = None
    fill_opacity: float = 1.0
    bbox: BBox


class VehicleDrawing(BaseModel):
    """A parsed vector drawing of a vehicle."""

    model_config = ConfigDict(extra="forbid")

    width: float
    height: float
    view: VehicleViewKind = VehicleViewKind.UNKNOWN
    labels: list[str] = Field(default_factory=list)
    shapes: list[SvgShape] = Field(default_factory=list)
    body: SvgShape | None = None


def _float(value: str | None, default: float = 0.0) -> float:
    try:
        return float(value) if value is not None else default
    except (TypeError, ValueError):
        return default


def _numbers(data: str) -> list[float]:
    return [float(token) for token in _NUMBER_RE.findall(data or "")]


def _points_bbox(data: str) -> BBox | None:
    numbers = _numbers(data)
    if len(numbers) < 4:
        return None
    xs = numbers[0::2]
    ys = numbers[1::2]
    width = max(xs) - min(xs)
    height = max(ys) - min(ys)
    if width <= 0 or height <= 0:
        return None
    return BBox(x=min(xs), y=min(ys), width=width, height=height)


def shape_bbox(element: ET.Element) -> BBox | None:
    """Approximate the bounding box of a supported SVG shape."""
    tag = element.tag.replace(_SVG_NS, "")
    if tag == "rect":
        bbox = BBox(
            x=_float(element.get("x")),
            y=_float(element.get("y")),
            width=_float(element.get("width")),
            height=_float(element.get("height")),
        )
        return bbox if bbox.area > 0 else None
    if tag == "circle":
        cx = _float(element.get("cx"))
        cy = _float(element.get("cy"))
        radius = _float(element.get("r"))
        if radius <= 0:
            return None
        return BBox(x=cx - radius, y=cy - radius, width=2 * radius, height=2 * radius)
    if tag == "ellipse":
        cx = _float(element.get("cx"))
        cy = _float(element.get("cy"))
        rx = _float(element.get("rx"))
        ry = _float(element.get("ry"))
        if rx <= 0 or ry <= 0:
            return None
        return BBox(x=cx - rx, y=cy - ry, width=2 * rx, height=2 * ry)
    if tag == "path":
        return _points_bbox(element.get("d") or "")
    if tag in ("polygon", "polyline"):
        return _points_bbox(element.get("points") or "")
    return None


def detect_view(labels: list[str]) -> VehicleViewKind:
    """Infer the view orientation from the drawing's printed labels."""
    text = fold_text(" ".join(labels))
    if not text:
        return VehicleViewKind.UNKNOWN
    for view, markers in _VIEW_MARKERS:
        if any(marker in text for marker in markers):
            return VehicleViewKind(view)
    return VehicleViewKind.UNKNOWN


def _select_body(
    shapes: list[SvgShape],
    canvas_width: float,
    canvas_height: float,
) -> SvgShape | None:
    """The vehicle body is the largest shape covering the canvas centre.

    In the shipped drawings the body always spans the middle of the frame while
    background slabs sit at the edges; the fallback keeps the selector usable for
    atypical compositions.
    """
    if canvas_width <= 0 or canvas_height <= 0:
        return None
    canvas_area = canvas_width * canvas_height
    centre_x = canvas_width / 2.0
    centre_y = canvas_height / 2.0

    def contains_centre(shape: SvgShape) -> bool:
        box = shape.bbox
        return (
            box.x <= centre_x <= box.x + box.width
            and box.y <= centre_y <= box.y + box.height
        )

    candidates = [
        shape
        for shape in shapes
        if 0.10 <= shape.bbox.area / canvas_area <= 0.85
    ]
    centred = [shape for shape in candidates if contains_centre(shape)]
    pool = centred or candidates
    if not pool:
        return None
    return max(pool, key=lambda shape: shape.bbox.area)


def parse_svg(path: Path) -> VehicleDrawing:
    """Parse a vector drawing into a :class:`VehicleDrawing`.

    Raises :class:`xml.etree.ElementTree.ParseError` (or ``OSError``) when the file
    cannot be read as SVG; callers translate that into a ``low_quality`` report.
    """
    root = ET.parse(path).getroot()
    width = _float(root.get("width"), 1200.0)
    height = _float(root.get("height"), 700.0)

    labels: list[str] = []
    shapes: list[SvgShape] = []
    for element in root.iter():
        if not isinstance(element.tag, str):
            continue
        tag = element.tag.replace(_SVG_NS, "")
        if tag in ("title", "desc"):
            if element.text and element.text.strip():
                labels.append(element.text.strip())
        elif tag == "text":
            content = "".join(element.itertext()).strip()
            if content:
                labels.append(content)
        elif tag in _SHAPE_TAGS:
            bbox = shape_bbox(element)
            if bbox is None:
                continue
            fill = (element.get("fill") or "").strip().lower() or None
            shapes.append(
                SvgShape(
                    tag=tag,
                    fill=fill,
                    fill_opacity=_float(element.get("fill-opacity"), 1.0),
                    bbox=bbox,
                )
            )

    return VehicleDrawing(
        width=width,
        height=height,
        view=detect_view(labels),
        labels=labels,
        shapes=shapes,
        body=_select_body(shapes, width, height),
    )
