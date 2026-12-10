"""Convertit n'importe quel format d'image en JPEG avant l'envoi au modele de vision."""
from __future__ import annotations

import io
import xml.etree.ElementTree as ET
from pathlib import Path

from PIL import Image, ImageOps

try:  # photos iPhone (.heic) : facultatif
    from pillow_heif import register_heif_opener

    register_heif_opener()
except ImportError:
    pass

RASTER_SUFFIXES = {".png", ".jpg", ".jpeg", ".jfif", ".webp", ".bmp", ".gif", ".tif", ".tiff",
                   ".heic", ".heif", ".avif"}
MAX_SIDE = 1600  # suffisant pour voir un dommage, et la requete reste legere


def _render_svg(path: Path) -> bytes:
    """Rend le SVG en PNG SANS ses textes : le modele ne doit pas lire la reponse ecrite dessus."""
    import pymupdf

    root = ET.parse(path).getroot()
    hidden = {"text", "title", "desc"}
    for parent in list(root.iter()):
        for child in list(parent):
            if child.tag.rsplit("}", 1)[-1] in hidden:
                parent.remove(child)
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    with pymupdf.open(stream=ET.tostring(root), filetype="svg") as doc:
        return doc[0].get_pixmap(dpi=144).tobytes("png")


def to_jpeg(path: Path) -> bytes:
    """Leve une exception si le fichier n'est pas une image lisible."""
    source = io.BytesIO(_render_svg(path)) if path.suffix.lower() == ".svg" else path
    with Image.open(source) as img:
        img = ImageOps.exif_transpose(img).convert("RGBA")
        img.thumbnail((MAX_SIDE, MAX_SIDE))
        flat = Image.new("RGB", img.size, "white")  # fond blanc sous la transparence
        flat.paste(img, mask=img.getchannel("A"))
        out = io.BytesIO()
        flat.save(out, "JPEG", quality=88)  # les metadonnees (GPS) ne sont pas recopiees
    return out.getvalue()
