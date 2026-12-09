"""Content checks before storage. Attachments are never served as active browser content."""

import io
import json
import re
import wave
import warnings
import unicodedata
from pathlib import PureWindowsPath
from xml.etree import ElementTree

from fastapi import HTTPException
from PIL import Image
from pypdf import PdfReader
from extractors.audio import sniff_audio

SVG_TAGS = set(
    "svg g title desc rect path circle ellipse line polyline polygon text tspan".split()
)
SVG_ATTRS = set(
    "id width height viewBox role aria-labelledby x y x1 y1 x2 y2 cx cy rx ry r d points fill stroke opacity stroke-opacity fill-opacity stroke-width stroke-dasharray font-family font-size font-weight transform text-anchor xmlns".split()
)
SVG_NS = "{http://www.w3.org/2000/svg}"
EXTENSIONS = {
    ".svg": "image/svg+xml",
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".json": "application/json",
    ".txt": "text/plain",
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".ogg": "audio/ogg",
    ".m4a": "audio/mp4",
    ".webm": "audio/webm",
}


def safe_svg(data):
    xml = data.decode("utf-8-sig")
    if (
        "\x00" in xml
        or "<!" in xml
        or "<?" in xml.removeprefix('<?xml version="1.0"?>')
    ):
        raise ValueError()
    root = ElementTree.fromstring(xml)
    if root.tag not in ("svg", SVG_NS + "svg"):
        raise ValueError()
    for n, node in enumerate(root.iter()):
        if n > 10000 or node.tag.removeprefix(SVG_NS) not in SVG_TAGS:
            raise ValueError()
        for key, v in node.attrib.items():
            if key not in SVG_ATTRS:
                raise ValueError()
            if key in ("stroke", "fill") and not re.fullmatch(
                r"#[a-fA-F0-9]{3,8}|[a-zA-Z]{1,32}", v
            ):
                raise ValueError()


def validate_file(filename, media, data):
    name = PureWindowsPath(filename)
    if (
        name.drive
        or name.name != filename
        or filename in {".", ".."}
        or any(unicodedata.category(c) in {"Cf", "Cc"} for c in filename)
        or ":" in filename
        or "#" in filename
    ):
        raise HTTPException(422, "invalid_filename")
    media = {"audio/x-wav": "audio/wav", "text/markdown": "text/plain"}.get(
        media, media
    )
    if EXTENSIONS.get(name.suffix.lower(), media) != media:
        raise HTTPException(415, "media_type_mismatch")
    try:
        if media == "image/svg+xml":
            safe_svg(data)
        elif media.startswith("image/"):
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(
                    io.BytesIO(data),
                    formats=[
                        {
                            "image/jpeg": "JPEG",
                            "image/png": "PNG",
                            "image/webp": "WEBP",
                        }[media]
                    ],
                ) as im:
                    if im.width * im.height > 40_000_000:
                        raise ValueError()
                    im.verify()
        elif media == "application/json":
            if not isinstance(json.loads(data.decode("utf-8-sig")), dict):
                raise ValueError()
        elif media == "application/pdf":
            if not data.startswith(b"%PDF-") or not data.rstrip().endswith(b"%%EOF"):
                raise ValueError()
            pdf = PdfReader(io.BytesIO(data), strict=True)
            if pdf.is_encrypted or not 1 <= len(pdf.pages) <= 50:
                raise ValueError()
        elif media.startswith("audio/"):
            if sniff_audio(data) != media:
                raise ValueError()
            if media == "audio/wav":
                with wave.open(io.BytesIO(data)) as audio:
                    if (
                        audio.getnframes() * audio.getsampwidth() * audio.getnchannels()
                        > len(data)
                    ):
                        raise ValueError()
        elif media == "text/plain":
            text = data.decode("utf-8-sig")
            if any(
                ord(c) < 32 and c not in "\n\r\t" for c in text
            ) or text.lstrip().startswith(("<", "%PDF-")):
                raise ValueError()
        else:
            raise ValueError()
    except Exception:
        raise HTTPException(422, "invalid_attachment_content") from None
