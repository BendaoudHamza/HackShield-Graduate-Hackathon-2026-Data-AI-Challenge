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

import colorsys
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


class Severity(str, Enum):
    """Damage severity graded from the damaged area."""

    NONE = "none"
    LIGHT = "light"
    MODERATE = "moderate"
    SEVERE = "severe"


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


class DamageFinding(BaseModel):
    """A damage region detected from the drawing's geometry."""

    model_config = ConfigDict(extra="forbid")

    zone: str
    bbox: BBox
    area_ratio: float
    severity: Severity = Severity.NONE
    fill: str | None = None


_SEVERITY_BANDS: tuple[tuple[float, Severity], ...] = (
    (0.01, Severity.NONE),
    (0.04, Severity.LIGHT),
    (0.12, Severity.MODERATE),
)

_SEVERITY_ORDER: dict[Severity, int] = {
    Severity.NONE: 0,
    Severity.LIGHT: 1,
    Severity.MODERATE: 2,
    Severity.SEVERE: 3,
}


def severity_from_ratio(ratio: float) -> Severity:
    """Grade severity from the damaged-area / body-area ratio.

    Bands: under 1 % none, under 4 % light, under 12 % moderate, otherwise severe.
    """
    for threshold, severity in _SEVERITY_BANDS:
        if ratio < threshold:
            return severity
    return Severity.SEVERE


def overall_severity(findings: list[DamageFinding]) -> Severity:
    """The most severe finding of a view (``none`` when the view is clear)."""
    if not findings:
        return Severity.NONE
    return max(findings, key=lambda finding: _SEVERITY_ORDER[finding.severity]).severity


def _hex_rgb(fill: str | None) -> tuple[float, float, float] | None:
    """Parse ``#rgb``/``#rrggbb`` into floats in [0, 1]."""
    if not fill:
        return None
    text = fill.strip().lstrip("#")
    if len(text) == 3:
        text = "".join(character * 2 for character in text)
    if len(text) != 6:
        return None
    try:
        return tuple(int(text[index:index + 2], 16) / 255.0 for index in (0, 2, 4))
    except ValueError:
        return None


def is_alert_fill(fill: str | None) -> bool:
    """Whether a fill belongs to the red/orange alert band.

    Damage overlays in the drawings use saturated red tones; the vehicle body and
    background use low-saturation greys, blues and beiges.
    """
    rgb = _hex_rgb(fill)
    if rgb is None:
        return False
    hue, saturation, value = colorsys.rgb_to_hsv(*rgb)
    if saturation < 0.45 or value < 0.35:
        return False
    hue_degrees = hue * 360.0
    return hue_degrees <= 25.0 or hue_degrees >= 335.0


def infer_zone(drawing: VehicleDrawing, bbox: BBox) -> str:
    """Map a damage region to a canonical zone using the view orientation."""
    body = drawing.body
    if body is None:
        return "unknown"
    body_box = body.bbox
    centre_x, centre_y = bbox.center
    x_fraction = (centre_x - body_box.x) / max(body_box.width, 1e-6)
    y_fraction = (centre_y - body_box.y) / max(body_box.height, 1e-6)

    if drawing.view is VehicleViewKind.SIDE:
        if y_fraction < 0.35:
            return "roof"
        if x_fraction < 0.25:
            return "front_left_fender"
        if x_fraction < 0.55:
            return "front_left_door"
        if x_fraction < 0.80:
            return "rear_left_door"
        return "rear_left_quarter"

    if drawing.view is VehicleViewKind.FRONT:
        if y_fraction < 0.30:
            return "hood"
        if y_fraction < 0.50:
            return "windshield"
        if x_fraction < 0.20:
            return "front_left_fender"
        if x_fraction > 0.80:
            return "front_right_fender"
        return "front_bumper"

    if drawing.view is VehicleViewKind.REAR:
        if y_fraction < 0.35:
            return "trunk"
        if x_fraction < 0.20:
            return "rear_left_quarter"
        if x_fraction > 0.80:
            return "rear_right_quarter"
        return "rear_bumper"

    return "unknown"


def damage_findings(drawing: VehicleDrawing) -> list[DamageFinding]:
    """Detect alert-coloured damage overlays and label their zones.

    A shape is treated as a damage overlay when its fill is in the alert band, it is
    translucent (overlays are drawn on top of the vehicle), and it does not cover half
    the canvas (which would mark a background rather than a damage region).
    """
    body = drawing.body
    if body is None:
        return []
    canvas_area = drawing.width * drawing.height
    body_area = max(body.bbox.area, 1e-6)
    findings: list[DamageFinding] = []
    for shape in drawing.shapes:
        if shape is body:
            continue
        if not is_alert_fill(shape.fill):
            continue
        if shape.fill_opacity > 0.9:
            continue
        if canvas_area > 0 and shape.bbox.area / canvas_area > 0.5:
            continue
        ratio = shape.bbox.area / body_area
        findings.append(
            DamageFinding(
                zone=infer_zone(drawing, shape.bbox),
                bbox=shape.bbox,
                area_ratio=round(ratio, 4),
                severity=severity_from_ratio(ratio),
                fill=shape.fill,
            )
        )
    return findings
