from dataclasses import dataclass
import math
import multiprocessing
import os
from pathlib import Path
import re
import stat
import struct
import tempfile
import time
from typing import Any
import xml.etree.ElementTree as ElementTree

import cairosvg
from defusedxml import ElementTree as SafeElementTree
from defusedxml.common import DefusedXmlException

from app.clients.gemini import MAX_REQUEST_ATTACHMENT_BYTES
from app.core.config import get_settings
from app.ingestion.models import PreparedAttachment

MAX_BINARY_ATTACHMENT_BYTES = MAX_REQUEST_ATTACHMENT_BYTES
MAX_TEXT_ATTACHMENT_BYTES = 1024 * 1024
MAX_SVG_INPUT_BYTES = 256 * 1024
MAX_SVG_ELEMENTS = 1000
MAX_SVG_DEPTH = 32
MAX_SVG_ATTRIBUTES = 4000
MAX_SVG_TEXT_CHARS = 32 * 1024
MAX_SVG_PATH_DATA_CHARS = 64 * 1024
MAX_SVG_DIMENSION = 100_000
MAX_PREPARED_DIMENSION = 1024
MAX_PREPARED_PIXELS = MAX_PREPARED_DIMENSION * MAX_PREPARED_DIMENSION
MAX_PREPARED_PNG_BYTES = 8 * 1024 * 1024
MAX_SVG_RENDER_TIMEOUT_SECONDS = 30.0
_PROCESS_CLEANUP_GRACE_SECONDS = 0.1

_SVG_NAMESPACE = "http://www.w3.org/2000/svg"
_SVG = f"{{{_SVG_NAMESPACE}}}"
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_NUMBER = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$")
_VIEWBOX_SEPARATOR = re.compile(r"[\s,]+")
_PATH_DATA = re.compile(r"^[MmLlHhVvCcSsQqTtAaZz0-9.,\s+\-]*$")
_NUMERIC_LIST = re.compile(r"^[0-9.,\s+\-]+$")
_HEX_COLOR = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
_SAFE_ID = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]{0,63}$")
_SAFE_COLORS = {"none", "white", "black"}
_ALLOWED_ELEMENTS = {"svg", "title", "desc", "rect", "path", "circle", "text"}
_UNSAFE_ELEMENTS = {
    "a",
    "animate",
    "animatemotion",
    "animatetransform",
    "foreignobject",
    "image",
    "script",
    "set",
    "style",
    "use",
}
_ELEMENT_ATTRIBUTES = {
    "svg": {"width", "height", "viewBox", "role", "aria-labelledby"},
    "title": {"id"},
    "desc": {"id"},
    "rect": {"x", "y", "width", "height", "rx", "ry", "fill", "stroke", "stroke-width"},
    "path": {"d", "fill", "stroke", "stroke-width", "fill-opacity", "stroke-dasharray"},
    "circle": {"cx", "cy", "r", "fill", "stroke", "stroke-width"},
    "text": {"x", "y", "font-family", "font-size", "font-weight", "fill"},
}
_NUMERIC_ATTRIBUTES = {
    "x",
    "y",
    "width",
    "height",
    "rx",
    "ry",
    "cx",
    "cy",
    "r",
    "stroke-width",
    "font-size",
}
_RESOURCE_VALUE_MARKERS = ("url(", "http:", "https:", "file:", "data:", "//")


@dataclass(frozen=True)
class PreparedContent:
    """In-memory content prepared for a downstream multimodal consumer."""

    source_ref: str
    source_format: str
    source_mime_type: str
    prepared_format: str
    prepared_mime_type: str
    data: bytes | None = None
    text_content: str | None = None
    width: int | None = None
    height: int | None = None


class AttachmentPreparationError(ValueError):
    """Sanitized error raised when an attachment cannot be prepared."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


def prepare_attachment(attachment: PreparedAttachment) -> PreparedContent:
    """Read and prepare an already resolved and technically classified file."""
    if not isinstance(attachment, PreparedAttachment):
        raise TypeError("attachment must be a PreparedAttachment")

    source_format = attachment.classification.file_format
    source_mime_type = attachment.classification.mime_type
    source_category = attachment.classification.category

    if source_format == "txt":
        if source_mime_type != "text/plain" or source_category != "document":
            raise AttachmentPreparationError("unsupported_input", "Prepared TXT metadata is inconsistent.")
        raw = _read_bounded(attachment.resolved_path, MAX_TEXT_ATTACHMENT_BYTES)
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise AttachmentPreparationError("invalid_text_encoding", "Text attachment is not valid UTF-8.") from None
        if not text.strip():
            raise AttachmentPreparationError("empty_attachment", "Text attachment is empty.")
        return PreparedContent(
            source_ref=attachment.source_ref,
            source_format=source_format,
            source_mime_type=source_mime_type,
            prepared_format="txt",
            prepared_mime_type="text/plain",
            text_content=text,
        )

    if source_format == "svg":
        if source_mime_type != "image/svg+xml" or source_category != "image":
            raise AttachmentPreparationError("unsupported_input", "Prepared SVG metadata is inconsistent.")
        raw = _read_bounded(attachment.resolved_path, MAX_SVG_INPUT_BYTES)
        sanitized, width, height = _sanitize_and_measure_svg(raw)
        png = _render_svg_in_process(
            sanitized,
            width,
            height,
            get_settings().svg_render_timeout_seconds,
        )
        output_width, output_height = _validate_png(png, width, height)
        return PreparedContent(
            source_ref=attachment.source_ref,
            source_format=source_format,
            source_mime_type=source_mime_type,
            prepared_format="png",
            prepared_mime_type="image/png",
            data=png,
            width=output_width,
            height=output_height,
        )

    expected = {
        "jpeg": ("image/jpeg", "image"),
        "png": ("image/png", "image"),
        "pdf": ("application/pdf", "document"),
    }.get(source_format)
    if expected is None:
        raise AttachmentPreparationError("unsupported_input", "Technical attachment format is unsupported.")
    if (source_mime_type, source_category) != expected:
        raise AttachmentPreparationError("unsupported_input", "Prepared attachment metadata is inconsistent.")
    data = _read_bounded(attachment.resolved_path, MAX_BINARY_ATTACHMENT_BYTES)
    return PreparedContent(
        source_ref=attachment.source_ref,
        source_format=source_format,
        source_mime_type=source_mime_type,
        prepared_format=source_format,
        prepared_mime_type=source_mime_type,
        data=data,
    )


def _render_svg_worker(
    status_connection: Any,
    sanitized_svg: bytes,
    width: int,
    height: int,
    output_path: str,
) -> None:
    """Render in a spawned process and transfer only a small status over IPC."""
    try:
        png = cairosvg.svg2png(
            bytestring=sanitized_svg,
            output_width=width,
            output_height=height,
            unsafe=False,
        )
        if len(png) > MAX_PREPARED_PNG_BYTES:
            status_connection.send("output_too_large")
            return
        Path(output_path).write_bytes(png)
        status_connection.send("ok")
    except Exception:
        try:
            status_connection.send("render_failed")
        except (BrokenPipeError, EOFError, OSError):
            pass
    finally:
        status_connection.close()


def _render_svg_in_process(
    sanitized_svg: bytes,
    width: int,
    height: int,
    timeout_seconds: float,
    *,
    worker_target: Any = _render_svg_worker,
) -> bytes:
    """Run SVG rendering under a deadline, terminating and reaping its worker."""
    if (
        not math.isfinite(timeout_seconds)
        or timeout_seconds <= 0
        or timeout_seconds > MAX_SVG_RENDER_TIMEOUT_SECONDS
    ):
        raise AttachmentPreparationError(
            "render_configuration_error",
            "SVG rendering timeout is outside the supported range.",
        )

    file_descriptor, output_path = tempfile.mkstemp(prefix="vericlaim-svg-", suffix=".png")
    os.close(file_descriptor)
    try:
        context = multiprocessing.get_context("spawn")
        receiver, sender = context.Pipe(duplex=False)
        process = context.Process(
            target=worker_target,
            args=(sender, sanitized_svg, width, height, output_path),
            daemon=True,
        )
    except Exception:
        try:
            Path(output_path).unlink(missing_ok=True)
        except OSError:
            pass
        raise AttachmentPreparationError(
            "svg_render_failed",
            "SVG renderer could not be started.",
        ) from None
    started = False
    deadline = time.monotonic() + timeout_seconds
    try:
        try:
            process.start()
            started = True
            sender.close()
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not receiver.poll(remaining):
                raise AttachmentPreparationError(
                    "render_timeout",
                    "SVG rendering exceeded its configured time limit.",
                )
            if time.monotonic() >= deadline:
                raise AttachmentPreparationError(
                    "render_timeout",
                    "SVG rendering exceeded its configured time limit.",
                )
            try:
                status = receiver.recv()
            except (EOFError, OSError):
                raise AttachmentPreparationError(
                    "svg_render_failed",
                    "SVG renderer exited before returning a result.",
                ) from None
            if status == "output_too_large":
                raise AttachmentPreparationError(
                    "prepared_content_too_large",
                    "Prepared PNG exceeds its size limit.",
                )
            if status != "ok":
                raise AttachmentPreparationError(
                    "svg_render_failed",
                    "SVG could not be safely rasterized.",
                )

            remaining = deadline - time.monotonic()
            process.join(max(remaining, 0))
            if process.is_alive() or time.monotonic() >= deadline:
                raise AttachmentPreparationError(
                    "render_timeout",
                    "SVG rendering exceeded its configured time limit.",
                )
            if process.exitcode != 0:
                raise AttachmentPreparationError(
                    "svg_render_failed",
                    "SVG renderer exited before returning a result.",
                )

            output = Path(output_path)
            if output.stat().st_size > MAX_PREPARED_PNG_BYTES:
                raise AttachmentPreparationError(
                    "prepared_content_too_large",
                    "Prepared PNG exceeds its size limit.",
                )
            with output.open("rb") as file:
                png = file.read(MAX_PREPARED_PNG_BYTES + 1)
            if time.monotonic() > deadline:
                raise AttachmentPreparationError(
                    "render_timeout",
                    "SVG rendering exceeded its configured time limit.",
                )
            if len(png) > MAX_PREPARED_PNG_BYTES:
                raise AttachmentPreparationError(
                    "prepared_content_too_large",
                    "Prepared PNG exceeds its size limit.",
                )
            return png
        except AttachmentPreparationError:
            raise
        except (OSError, RuntimeError, ValueError) as exc:
            raise AttachmentPreparationError(
                "svg_render_failed",
                "SVG could not be safely rasterized.",
            ) from None
    finally:
        receiver.close()
        try:
            sender.close()
        except OSError:
            pass
        if started and process.is_alive():
            try:
                process.terminate()
            except (OSError, ValueError):
                pass
            process.join(_PROCESS_CLEANUP_GRACE_SECONDS)
            if process.is_alive():
                try:
                    process.kill()
                except (AttributeError, OSError, ValueError):
                    pass
                process.join(_PROCESS_CLEANUP_GRACE_SECONDS)
        if started and not process.is_alive():
            process.close()
        try:
            Path(output_path).unlink(missing_ok=True)
        except OSError:
            pass


def _read_bounded(path: Path, maximum_bytes: int) -> bytes:
    try:
        file_stat = path.stat()
        if not stat.S_ISREG(file_stat.st_mode):
            raise AttachmentPreparationError("attachment_read_failed", "Prepared attachment is not a regular file.")
        if file_stat.st_size > maximum_bytes:
            raise AttachmentPreparationError("attachment_too_large", "Attachment exceeds its supported size limit.")
        with path.open("rb") as file:
            data = file.read(maximum_bytes + 1)
    except AttachmentPreparationError:
        raise
    except FileNotFoundError:
        raise AttachmentPreparationError("attachment_not_found", "Prepared attachment is no longer available.") from None
    except OSError:
        raise AttachmentPreparationError("attachment_read_failed", "Prepared attachment could not be read.") from None
    if len(data) > maximum_bytes:
        raise AttachmentPreparationError("attachment_too_large", "Attachment exceeds its supported size limit.")
    if not data:
        raise AttachmentPreparationError("empty_attachment", "Prepared attachment is empty.")
    return data


def _sanitize_and_measure_svg(raw: bytes) -> tuple[bytes, int, int]:
    try:
        root = SafeElementTree.fromstring(
            raw,
            forbid_dtd=True,
            forbid_entities=True,
            forbid_external=True,
        )
    except DefusedXmlException:
        raise AttachmentPreparationError("unsafe_svg", "SVG contains a forbidden XML construct.") from None
    except (ElementTree.ParseError, ValueError):
        raise AttachmentPreparationError("invalid_svg", "SVG XML is malformed.") from None

    if root.tag != f"{_SVG}svg":
        raise AttachmentPreparationError("invalid_svg", "SVG root element is invalid.")

    element_count = 0
    attribute_count = 0
    text_chars = 0
    identifiers: set[str] = set()
    labelled_ids: list[str] = []
    stack: list[tuple[Any, int]] = [(root, 1)]
    while stack:
        element, depth = stack.pop()
        element_count += 1
        if element_count > MAX_SVG_ELEMENTS or depth > MAX_SVG_DEPTH:
            raise AttachmentPreparationError("svg_complexity_exceeded", "SVG structure exceeds supported complexity.")
        if not isinstance(element.tag, str) or not element.tag.startswith(_SVG):
            raise AttachmentPreparationError("unsafe_svg", "SVG contains a foreign or unsupported element.")
        tag = element.tag[len(_SVG):]
        if tag not in _ALLOWED_ELEMENTS:
            if tag.lower() in _UNSAFE_ELEMENTS:
                raise AttachmentPreparationError("unsafe_svg", "SVG contains an unsafe element.")
            raise AttachmentPreparationError("unsupported_svg", "SVG uses an unsupported element.")
        if tag in {"title", "desc", "text"} and list(element):
            raise AttachmentPreparationError("unsupported_svg", "Nested markup inside SVG text is unsupported.")

        attribute_count += len(element.attrib)
        if attribute_count > MAX_SVG_ATTRIBUTES:
            raise AttachmentPreparationError("svg_complexity_exceeded", "SVG has too many attributes.")
        for raw_name, value in element.attrib.items():
            if len(value) > MAX_SVG_PATH_DATA_CHARS:
                raise AttachmentPreparationError("svg_complexity_exceeded", "SVG attribute is too large.")
            name = raw_name.rsplit("}", 1)[-1]
            if name.lower().startswith("on") or name.lower() in {"href", "style", "src", "base"}:
                raise AttachmentPreparationError("unsafe_svg", "SVG contains an unsafe resource or event attribute.")
            if raw_name != name or name not in _ELEMENT_ATTRIBUTES[tag]:
                raise AttachmentPreparationError("unsupported_svg", "SVG uses an unsupported attribute.")
            _validate_attribute(tag, name, value)
            if name == "id":
                identifiers.add(value)
            elif name == "aria-labelledby":
                labelled_ids.extend(value.split())

        node_text = element.text or ""
        text_chars += len(node_text) + len(element.tail or "")
        if text_chars > MAX_SVG_TEXT_CHARS:
            raise AttachmentPreparationError("svg_complexity_exceeded", "SVG text exceeds its supported limit.")
        if tag not in {"title", "desc", "text"} and node_text.strip():
            raise AttachmentPreparationError("unsupported_svg", "Text outside SVG text elements is unsupported.")
        stack.extend((child, depth + 1) for child in reversed(list(element)))

    if any(identifier not in identifiers for identifier in labelled_ids):
        raise AttachmentPreparationError("invalid_svg", "SVG accessibility references are invalid.")

    width, height = _svg_dimensions(root)
    scale = min(1.0, MAX_PREPARED_DIMENSION / max(width, height))
    output_width = max(1, round(width * scale))
    output_height = max(1, round(height * scale))
    if output_width * output_height > MAX_PREPARED_PIXELS:
        raise AttachmentPreparationError("svg_dimensions_exceeded", "SVG output exceeds its pixel limit.")
    sanitized = SafeElementTree.tostring(root, encoding="utf-8", xml_declaration=True)
    return sanitized, output_width, output_height


def _validate_attribute(tag: str, name: str, value: str) -> None:
    if name in _NUMERIC_ATTRIBUTES:
        number = _parse_number(value, name)
        if name in {"width", "height", "r", "rx", "ry", "stroke-width", "font-size"} and number < 0:
            raise AttachmentPreparationError("invalid_svg", "SVG contains an invalid numeric attribute.")
        if abs(number) > MAX_SVG_DIMENSION:
            raise AttachmentPreparationError("svg_dimensions_exceeded", "SVG dimensions exceed the supported limit.")
        if name == "font-size" and not 1 <= number <= 256:
            raise AttachmentPreparationError("invalid_svg", "SVG font size is outside its supported range.")
        if name == "stroke-width" and number > 128:
            raise AttachmentPreparationError("invalid_svg", "SVG stroke width is outside its supported range.")
    elif name == "viewBox":
        values = _VIEWBOX_SEPARATOR.split(value.strip())
        if len(values) != 4:
            raise AttachmentPreparationError("invalid_svg_dimensions", "SVG viewBox is invalid.")
        numbers = [_parse_number(item, name) for item in values]
        if numbers[2] <= 0 or numbers[3] <= 0 or max(numbers[2:]) > MAX_SVG_DIMENSION:
            raise AttachmentPreparationError("svg_dimensions_exceeded", "SVG viewBox dimensions exceed the supported limit.")
    elif name in {"fill", "stroke"}:
        if value.lower() not in _SAFE_COLORS and not _HEX_COLOR.fullmatch(value):
            if any(marker in value.lower() for marker in _RESOURCE_VALUE_MARKERS):
                raise AttachmentPreparationError("unsafe_svg", "SVG contains an external resource reference.")
            raise AttachmentPreparationError("unsupported_svg", "SVG uses an unsupported paint value.")
    elif name == "fill-opacity":
        if not 0 <= _parse_number(value, name) <= 1:
            raise AttachmentPreparationError("invalid_svg", "SVG opacity is outside its supported range.")
    elif name == "stroke-dasharray":
        if value != "none" and (not _NUMERIC_LIST.fullmatch(value) or not value.strip()):
            raise AttachmentPreparationError("invalid_svg", "SVG dash pattern is invalid.")
    elif name == "font-family" and value != "sans-serif":
        raise AttachmentPreparationError("unsupported_svg", "SVG font family is unsupported.")
    elif name == "font-weight" and value not in {"normal", "bold", "100", "200", "300", "400", "500", "600", "700", "800", "900"}:
        raise AttachmentPreparationError("unsupported_svg", "SVG font weight is unsupported.")
    elif name == "d":
        if not value.strip() or not _PATH_DATA.fullmatch(value):
            raise AttachmentPreparationError("unsupported_svg", "SVG path data uses unsupported syntax.")
    elif name == "role" and value != "img":
        raise AttachmentPreparationError("unsupported_svg", "SVG role is unsupported.")
    elif name == "aria-labelledby":
        if not value.split() or any(not _SAFE_ID.fullmatch(item) for item in value.split()):
            raise AttachmentPreparationError("invalid_svg", "SVG accessibility references are invalid.")
    elif name == "id" and not _SAFE_ID.fullmatch(value):
        raise AttachmentPreparationError("invalid_svg", "SVG identifier is invalid.")


def _parse_number(value: str, name: str) -> float:
    if not _NUMBER.fullmatch(value.strip()):
        raise AttachmentPreparationError("invalid_svg", f"SVG {name} value is invalid.")
    number = float(value)
    if not math.isfinite(number):
        raise AttachmentPreparationError("invalid_svg", f"SVG {name} value is invalid.")
    return number


def _svg_dimensions(root: Any) -> tuple[float, float]:
    view_box = root.attrib.get("viewBox")
    view_width: float | None = None
    view_height: float | None = None
    if view_box:
        values = [_parse_number(value, "viewBox") for value in _VIEWBOX_SEPARATOR.split(view_box.strip())]
        if len(values) != 4 or values[2] <= 0 or values[3] <= 0:
            raise AttachmentPreparationError("invalid_svg_dimensions", "SVG viewBox dimensions are invalid.")
        view_width, view_height = values[2], values[3]

    raw_width = root.attrib.get("width")
    raw_height = root.attrib.get("height")
    width = _parse_number(raw_width, "width") if raw_width is not None else None
    height = _parse_number(raw_height, "height") if raw_height is not None else None
    if width is None and height is None:
        width, height = view_width, view_height
    elif width is None and height is not None and view_width and view_height:
        width = height * view_width / view_height
    elif height is None and width is not None and view_width and view_height:
        height = width * view_height / view_width
    if width is None or height is None or width <= 0 or height <= 0:
        raise AttachmentPreparationError("invalid_svg_dimensions", "SVG needs valid intrinsic dimensions or a viewBox.")
    if max(width, height) > MAX_SVG_DIMENSION:
        raise AttachmentPreparationError("svg_dimensions_exceeded", "SVG dimensions exceed the supported limit.")
    return width, height


def _validate_png(data: bytes, expected_width: int, expected_height: int) -> tuple[int, int]:
    if len(data) > MAX_PREPARED_PNG_BYTES:
        raise AttachmentPreparationError("prepared_content_too_large", "Prepared PNG exceeds its size limit.")
    if (
        len(data) < 24
        or not data.startswith(_PNG_SIGNATURE)
        or data[8:12] != b"\x00\x00\x00\x0d"
        or data[12:16] != b"IHDR"
    ):
        raise AttachmentPreparationError("invalid_prepared_png", "Renderer did not produce a valid PNG header.")
    width, height = struct.unpack(">II", data[16:24])
    if (
        width < 1
        or height < 1
        or max(width, height) > MAX_PREPARED_DIMENSION
        or width * height > MAX_PREPARED_PIXELS
    ):
        raise AttachmentPreparationError("svg_dimensions_exceeded", "Rendered PNG dimensions exceed the supported limit.")
    expected_ratio = expected_width / expected_height
    if abs((width / height) - expected_ratio) > max(1 / height, 1 / expected_height) * 1.1:
        raise AttachmentPreparationError("invalid_prepared_png", "Rendered PNG aspect ratio is invalid.")
    return width, height
