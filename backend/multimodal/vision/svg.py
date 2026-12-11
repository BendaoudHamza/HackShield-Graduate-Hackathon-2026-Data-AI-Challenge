"""Safe SVG handling: sanitise, then rasterise with resvg (no network, no scripts).

Sanitisation removes everything that could execute, fetch external resources,
or leak the expected answer as readable text (<text>, <title>, <desc>,
<metadata>). The visual analysis therefore sees only the drawing itself.
"""

from __future__ import annotations

from backend.multimodal.common.env import getenv
import os
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

import defusedxml.ElementTree as DET

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
MAX_SVG_BYTES = int(getenv("MM_MAX_SVG_BYTES", str(2 * 1024 * 1024)))
MAX_RASTER_SIDE = int(getenv("MM_MAX_RASTER_SIDE", "2048"))

# Elements removed entirely (local names)
DANGEROUS = {"script", "foreignObject", "iframe", "embed", "object", "handler", "listener", "style"}
TEXTUAL = {"text", "title", "desc", "metadata", "tspan", "textPath"}


class SVGRejected(ValueError):
    pass


@dataclass
class SanitizeReport:
    removed_elements: dict[str, int] = field(default_factory=dict)
    removed_attributes: int = 0
    removed_text_chars: int = 0
    security_violations: int = 0

    def bump(self, name: str) -> None:
        self.removed_elements[name] = self.removed_elements.get(name, 0) + 1


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def sanitize_svg(svg_text: str, strip_text: bool = True) -> tuple[str, SanitizeReport]:
    if len(svg_text.encode("utf-8")) > MAX_SVG_BYTES:
        raise SVGRejected("SVG trop volumineux.")
    try:
        # defusedxml forbids entity expansion (billion laughs), external entities and DTDs
        root = DET.fromstring(svg_text, forbid_dtd=True)
    except Exception as exc:
        raise SVGRejected(f"SVG invalide ou dangereux: {type(exc).__name__}") from exc
    if _local(root.tag) != "svg":
        raise SVGRejected("La racine du document n'est pas <svg>.")

    report = SanitizeReport()
    remove = DANGEROUS | (TEXTUAL if strip_text else set())

    def walk(parent: ET.Element) -> None:
        for child in list(parent):
            name = _local(child.tag)
            if name in remove:
                if name in TEXTUAL:
                    report.removed_text_chars += len("".join(child.itertext()))
                else:
                    report.security_violations += 1
                report.bump(name)
                parent.remove(child)
                continue
            if name == "image":
                href = child.get(f"{{{XLINK_NS}}}href") or child.get("href") or ""
                if not href.lower().startswith(("data:image/png", "data:image/jpeg", "data:image/webp")):
                    report.bump("image(external)")
                    report.security_violations += 1
                    parent.remove(child)
                    continue
            walk(child)

    def clean_attrs(el: ET.Element) -> None:
        for attr in list(el.attrib):
            local = _local(attr).lower()
            value = el.attrib[attr].strip().lower()
            if local.startswith("on") or (local == "href" and not value.startswith(("#", "data:image/"))):
                del el.attrib[attr]
                report.removed_attributes += 1
                report.security_violations += 1
            elif "url(" in value and "url(#" not in value.replace(" ", ""):
                del el.attrib[attr]
                report.removed_attributes += 1
                report.security_violations += 1
            elif strip_text and local in {"aria-labelledby", "aria-label", "aria-describedby"}:
                del el.attrib[attr]
                report.removed_attributes += 1
        for child in el:
            clean_attrs(child)

    walk(root)
    clean_attrs(root)
    ET.register_namespace("", SVG_NS)
    ET.register_namespace("xlink", XLINK_NS)
    return ET.tostring(root, encoding="unicode"), report


def rasterize_svg(svg_text: str, max_side: int = MAX_RASTER_SIDE) -> bytes:
    """Rasterise a (sanitised) SVG to PNG bytes. Size is capped to avoid memory abuse."""
    import resvg_py

    root = DET.fromstring(svg_text, forbid_dtd=True)
    try:
        w = float(str(root.get("width", "0")).rstrip("px") or 0)
        h = float(str(root.get("height", "0")).rstrip("px") or 0)
    except ValueError:
        w = h = 0
    kwargs: dict = {"svg_string": svg_text, "background": "#ffffff", "skip_system_fonts": True}
    if w > max_side or h > max_side or w <= 0 or h <= 0:
        if w >= h:
            kwargs["width"] = max_side if (w <= 0 or w > max_side) else int(w)
        else:
            kwargs["height"] = max_side
    return bytes(resvg_py.svg_to_bytes(**kwargs))
