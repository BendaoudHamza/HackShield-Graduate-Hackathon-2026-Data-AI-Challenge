from hashlib import sha256
import multiprocessing
from pathlib import Path
import struct
import time
from tempfile import mkstemp as create_temp_file
from typing import Any

import pytest

from app.ingestion.classifier import FileClassification
from app.ingestion.loader import load_claim, load_claims
from app.ingestion.models import PreparedAttachment
from app.ingestion.pipeline import ingest_claim
from app.processing import attachment_preparation as preparation
from app.processing.attachment_preparation import (
    AttachmentPreparationError,
    PreparedContent,
    prepare_attachment,
)
from svg_worker_fixtures import (
    worker_crash,
    worker_failure,
    worker_invalid_png,
    worker_slow_with_markers,
    worker_too_large,
)

DATA_ROOT = Path(__file__).resolve().parents[2] / "data"
SVG_NS = "http://www.w3.org/2000/svg"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

SIMPLE_SVG = f'''<svg xmlns="{SVG_NS}" width="1200" height="600" viewBox="0 0 1200 600">
<rect width="1200" height="600" fill="#eef2f5"/>
<path d="M100 400 L300 200 L800 200 Z" fill="#4b6a7a" stroke="#243746" stroke-width="8"/>
<circle cx="400" cy="430" r="60" fill="#243746"/>
<text x="60" y="80" font-family="sans-serif" font-size="34" fill="#243746">SYNTHETIC VEHICLE</text>
</svg>'''.encode()


def _prepared(
    tmp_path: Path,
    *,
    file_format: str,
    mime_type: str,
    category: str,
    content: bytes,
    source_ref: str = "claim/attachment.svg",
) -> PreparedAttachment:
    path = tmp_path / f"source.{file_format}"
    path.write_bytes(content)
    return PreparedAttachment(
        source_ref=source_ref,
        declared_type="image" if category == "image" else "pdf",
        resolved_path=path.resolve(),
        classification=FileClassification(file_format, mime_type, category),
    )


def _dimensions(png: bytes) -> tuple[int, int]:
    assert png.startswith(PNG_SIGNATURE)
    assert png[12:16] == b"IHDR"
    return struct.unpack(">II", png[16:24])


@pytest.fixture
def svg_attachment(tmp_path: Path) -> PreparedAttachment:
    return _prepared(
        tmp_path,
        file_format="svg",
        mime_type="image/svg+xml",
        category="image",
        content=SIMPLE_SVG,
        source_ref="damage-left-side.svg",
    )


def test_svg_is_rasterized_in_memory_with_dimensions_and_provenance(svg_attachment: PreparedAttachment) -> None:
    original = svg_attachment.resolved_path.read_bytes()
    digest = sha256(original).hexdigest()

    prepared = prepare_attachment(svg_attachment)
    width, height = _dimensions(prepared.data or b"")

    assert prepared == PreparedContent(
        source_ref="damage-left-side.svg",
        source_format="svg",
        source_mime_type="image/svg+xml",
        prepared_format="png",
        prepared_mime_type="image/png",
        data=prepared.data,
        width=width,
        height=height,
    )
    assert prepared.text_content is None
    assert prepared.data is not None
    assert width <= preparation.MAX_PREPARED_DIMENSION
    assert height <= preparation.MAX_PREPARED_DIMENSION
    assert abs(width / height - 2.0) < 0.01
    assert svg_attachment.classification == FileClassification("svg", "image/svg+xml", "image")
    assert sha256(svg_attachment.resolved_path.read_bytes()).hexdigest() == digest


def test_repeated_svg_preparation_is_deterministic_and_does_not_modify_source(
    svg_attachment: PreparedAttachment,
) -> None:
    original = svg_attachment.resolved_path.read_bytes()

    first = prepare_attachment(svg_attachment)
    second = prepare_attachment(svg_attachment)

    assert first.data == second.data
    assert svg_attachment.resolved_path.read_bytes() == original


@pytest.mark.parametrize(
    ("file_format", "mime_type", "category", "content", "prepared_format", "prepared_mime"),
    [
        ("jpeg", "image/jpeg", "image", b"\xff\xd8\xffsynthetic jpeg", "jpeg", "image/jpeg"),
        ("png", "image/png", "image", PNG_SIGNATURE + b"synthetic", "png", "image/png"),
        ("pdf", "application/pdf", "document", b"%PDF-1.7 synthetic", "pdf", "application/pdf"),
    ],
)
def test_existing_binary_formats_preserve_bytes_and_metadata(
    tmp_path: Path,
    file_format: str,
    mime_type: str,
    category: str,
    content: bytes,
    prepared_format: str,
    prepared_mime: str,
) -> None:
    attachment = _prepared(
        tmp_path,
        file_format=file_format,
        mime_type=mime_type,
        category=category,
        content=content,
        source_ref=f"claim/file.{file_format}",
    )

    prepared = prepare_attachment(attachment)

    assert prepared.data == content
    assert prepared.text_content is None
    assert prepared.source_ref == attachment.source_ref
    assert prepared.source_format == file_format
    assert prepared.prepared_format == prepared_format
    assert prepared.source_mime_type == mime_type
    assert prepared.prepared_mime_type == prepared_mime
    assert prepared.width is None and prepared.height is None


def test_existing_txt_preparation_decodes_utf8_bom_without_changing_source(tmp_path: Path) -> None:
    text = "DEVIS SYNTHETIQUE\nMontant total : 1200 EUR\n"
    raw = b"\xef\xbb\xbf" + text.encode()
    attachment = _prepared(
        tmp_path,
        file_format="txt",
        mime_type="text/plain",
        category="document",
        content=raw,
        source_ref="repair-estimate.txt",
    )

    prepared = prepare_attachment(attachment)

    assert prepared.text_content == text
    assert prepared.data is None
    assert prepared.source_ref == "repair-estimate.txt"
    assert prepared.source_format == prepared.prepared_format == "txt"
    assert prepared.source_mime_type == prepared.prepared_mime_type == "text/plain"
    assert attachment.resolved_path.read_bytes() == raw


@pytest.mark.parametrize(
    ("svg", "expected_code"),
    [
        (b"<svg", "invalid_svg"),
        (b"<html><rect/></html>", "invalid_svg"),
        (
            f'<!DOCTYPE svg SYSTEM "http://example.invalid/evil.dtd"><svg xmlns="{SVG_NS}" width="10" height="10"/>'.encode(),
            "unsafe_svg",
        ),
        (
            f'<!DOCTYPE svg [<!ENTITY x "expanded">]><svg xmlns="{SVG_NS}" width="10" height="10">&x;</svg>'.encode(),
            "unsafe_svg",
        ),
        (
            f'<svg xmlns="{SVG_NS}" width="10" height="10"><script>alert(1)</script></svg>'.encode(),
            "unsafe_svg",
        ),
        (
            f'<svg xmlns="{SVG_NS}" width="10" height="10" onload="alert(1)"/>'.encode(),
            "unsafe_svg",
        ),
        (
            f'<svg xmlns="{SVG_NS}" width="10" height="10"><image href="https://example.invalid/a.png"/></svg>'.encode(),
            "unsafe_svg",
        ),
        (
            f'<svg xmlns="{SVG_NS}" width="10" height="10"><image href="http://example.invalid/a.png"/></svg>'.encode(),
            "unsafe_svg",
        ),
        (
            f'<svg xmlns="{SVG_NS}" width="10" height="10"><image href="file:///etc/passwd"/></svg>'.encode(),
            "unsafe_svg",
        ),
        (
            f'<svg xmlns="{SVG_NS}" width="10" height="10"><style>@import url(https://example.invalid/a.css);</style></svg>'.encode(),
            "unsafe_svg",
        ),
        (
            f'<svg xmlns="{SVG_NS}" width="10" height="10"><foreignObject><div/></foreignObject></svg>'.encode(),
            "unsafe_svg",
        ),
        (
            f'<svg xmlns="{SVG_NS}" xmlns:xlink="http://www.w3.org/1999/xlink" width="10" height="10"><rect xlink:href="file:///etc/passwd"/></svg>'.encode(),
            "unsafe_svg",
        ),
        (
            f'<svg xmlns="{SVG_NS}" width="10" height="10"><rect fill="url&#40;file:///etc/passwd&#41;"/></svg>'.encode(),
            "unsafe_svg",
        ),
        (
            f'<svg xmlns="{SVG_NS}" width="10" height="10"><g><rect/></g></svg>'.encode(),
            "unsupported_svg",
        ),
    ],
)
def test_malformed_or_unsafe_svg_is_rejected_before_renderer_or_resource_access(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    svg: bytes,
    expected_code: str,
) -> None:
    attachment = _prepared(
        tmp_path,
        file_format="svg",
        mime_type="image/svg+xml",
        category="image",
        content=svg,
    )
    calls: list[bytes] = []

    def forbidden_renderer(**kwargs: Any) -> bytes:
        calls.append(kwargs["bytestring"])
        raise AssertionError("unsafe SVG reached CairoSVG")

    monkeypatch.setattr(preparation.cairosvg, "svg2png", forbidden_renderer)

    with pytest.raises(AttachmentPreparationError) as error:
        prepare_attachment(attachment)

    assert error.value.code == expected_code
    assert calls == []


def test_external_resource_url_encoded_in_safe_attribute_is_rejected_before_rendering(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    svg = f'<svg xmlns="{SVG_NS}" width="10" height="10"><rect fill="url&#40;https://example.invalid/x&#41;"/></svg>'.encode()
    attachment = _prepared(
        tmp_path,
        file_format="svg",
        mime_type="image/svg+xml",
        category="image",
        content=svg,
    )
    monkeypatch.setattr(
        preparation.cairosvg,
        "svg2png",
        lambda **_kwargs: pytest.fail("unsafe reference reached CairoSVG"),
    )

    with pytest.raises(AttachmentPreparationError, match="external resource") as error:
        prepare_attachment(attachment)
    assert error.value.code == "unsafe_svg"


def test_input_size_xml_complexity_and_dimensions_are_bounded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    oversized = _prepared(
        tmp_path,
        file_format="svg",
        mime_type="image/svg+xml",
        category="image",
        content=b"x" * 20,
    )
    monkeypatch.setattr(preparation, "MAX_SVG_INPUT_BYTES", 10)
    with pytest.raises(AttachmentPreparationError) as error:
        prepare_attachment(oversized)
    assert error.value.code == "attachment_too_large"

    monkeypatch.setattr(preparation, "MAX_SVG_INPUT_BYTES", 256 * 1024)
    monkeypatch.setattr(preparation, "MAX_SVG_ELEMENTS", 2)
    complex_svg = f'<svg xmlns="{SVG_NS}" width="10" height="10"><rect/><circle/></svg>'.encode()
    complex_attachment = _prepared(
        tmp_path,
        file_format="svg",
        mime_type="image/svg+xml",
        category="image",
        content=complex_svg,
    )
    with pytest.raises(AttachmentPreparationError) as error:
        prepare_attachment(complex_attachment)
    assert error.value.code == "svg_complexity_exceeded"

    monkeypatch.setattr(preparation, "MAX_SVG_ELEMENTS", 1000)
    large_svg = f'<svg xmlns="{SVG_NS}" width="100001" height="1"/>'.encode()
    large_attachment = _prepared(
        tmp_path,
        file_format="svg",
        mime_type="image/svg+xml",
        category="image",
        content=large_svg,
    )
    with pytest.raises(AttachmentPreparationError) as error:
        prepare_attachment(large_attachment)
    assert error.value.code == "svg_dimensions_exceeded"


def test_rendering_failures_and_invalid_oversized_png_outputs_are_explicit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(AttachmentPreparationError) as error:
        preparation._render_svg_in_process(
            SIMPLE_SVG, 1200, 600, 5, worker_target=worker_failure
        )
    assert error.value.code == "svg_render_failed"

    monkeypatch.setattr(preparation, "_render_svg_in_process", lambda *_args: b"not a PNG")
    attachment = _prepared(
        tmp_path,
        file_format="svg",
        mime_type="image/svg+xml",
        category="image",
        content=SIMPLE_SVG,
    )
    with pytest.raises(AttachmentPreparationError) as error:
        prepare_attachment(attachment)
    assert error.value.code == "invalid_prepared_png"

    monkeypatch.setattr(preparation, "MAX_PREPARED_PNG_BYTES", 1)
    with pytest.raises(AttachmentPreparationError) as error:
        prepare_attachment(attachment)
    assert error.value.code == "prepared_content_too_large"


def test_spawned_worker_timeout_terminates_child_and_removes_temporary_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    created_paths: list[Path] = []

    def create_temp(*, prefix: str, suffix: str) -> tuple[int, str]:
        descriptor, name = create_temp_file(prefix=prefix, suffix=suffix, dir=tmp_path)
        created_paths.append(Path(name))
        return descriptor, name

    monkeypatch.setattr(preparation.tempfile, "mkstemp", create_temp)
    started_at = time.monotonic()
    with pytest.raises(AttachmentPreparationError) as error:
        preparation._render_svg_in_process(
            SIMPLE_SVG,
            1200,
            600,
            2.0,
            worker_target=worker_slow_with_markers,
        )
    elapsed = time.monotonic() - started_at

    assert error.value.code == "render_timeout"
    assert elapsed < 2.5
    assert len(created_paths) == 1
    output_path = created_paths[0]
    marker = Path(f"{output_path}.worker")
    assert marker.exists()
    assert marker.read_text(encoding="ascii").isdigit()
    assert not Path(f"{output_path}.finished").exists()
    assert not output_path.exists()
    assert not multiprocessing.active_children()
    marker.unlink()


@pytest.mark.parametrize(
    ("worker", "expected_code"),
    [
        (worker_crash, "svg_render_failed"),
        (worker_too_large, "prepared_content_too_large"),
    ],
)
def test_worker_crash_and_oversized_result_are_explicit_and_cleaned(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    worker: Any,
    expected_code: str,
) -> None:
    created_paths: list[Path] = []

    def create_temp(*, prefix: str, suffix: str) -> tuple[int, str]:
        descriptor, name = create_temp_file(prefix=prefix, suffix=suffix, dir=tmp_path)
        created_paths.append(Path(name))
        return descriptor, name

    monkeypatch.setattr(preparation.tempfile, "mkstemp", create_temp)
    with pytest.raises(AttachmentPreparationError) as error:
        preparation._render_svg_in_process(
            SIMPLE_SVG, 1200, 600, 5, worker_target=worker
        )
    assert error.value.code == expected_code
    assert len(created_paths) == 1
    assert not created_paths[0].exists()
    assert not multiprocessing.active_children()


def test_invalid_png_returned_by_worker_is_rejected_and_cleaned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    created_paths: list[Path] = []

    def create_temp(*, prefix: str, suffix: str) -> tuple[int, str]:
        descriptor, name = create_temp_file(prefix=prefix, suffix=suffix, dir=tmp_path)
        created_paths.append(Path(name))
        return descriptor, name

    monkeypatch.setattr(preparation.tempfile, "mkstemp", create_temp)
    png = preparation._render_svg_in_process(
        SIMPLE_SVG, 1200, 600, 5, worker_target=worker_invalid_png
    )
    with pytest.raises(AttachmentPreparationError) as error:
        preparation._validate_png(png, 1200, 600)
    assert error.value.code == "invalid_prepared_png"
    assert not created_paths[0].exists()


def test_ipc_creation_failure_is_sanitized_and_removes_temporary_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    created_paths: list[Path] = []

    def create_temp(*, prefix: str, suffix: str) -> tuple[int, str]:
        descriptor, name = create_temp_file(prefix=prefix, suffix=suffix, dir=tmp_path)
        created_paths.append(Path(name))
        return descriptor, name

    class BrokenContext:
        @staticmethod
        def Pipe(*, duplex: bool) -> Any:
            raise OSError("simulated IPC setup failure")

    monkeypatch.setattr(preparation.tempfile, "mkstemp", create_temp)
    monkeypatch.setattr(preparation.multiprocessing, "get_context", lambda _method: BrokenContext())
    with pytest.raises(AttachmentPreparationError) as error:
        preparation._render_svg_in_process(SIMPLE_SVG, 1200, 600, 5)

    assert error.value.code == "svg_render_failed"
    assert len(created_paths) == 1
    assert not created_paths[0].exists()


def test_missing_attachment_is_reported_without_exposing_local_path(tmp_path: Path) -> None:
    path = (tmp_path / "missing.svg").resolve()
    attachment = PreparedAttachment(
        source_ref="claim/missing.svg",
        declared_type="image",
        resolved_path=path,
        classification=FileClassification("svg", "image/svg+xml", "image"),
    )

    with pytest.raises(AttachmentPreparationError) as error:
        prepare_attachment(attachment)

    assert error.value.code == "attachment_not_found"
    assert str(path) not in str(error.value)


def test_all_official_claim_attachment_references_prepare_without_changing_sources() -> None:
    demo_path = DATA_ROOT / "sample-claim" / "claim.json"
    synthetic_path = DATA_ROOT / "synthetic-dataset" / "claims.json"
    raw_claims = [load_claim(demo_path), *load_claims(synthetic_path)]
    prepared_rows: list[tuple[str, PreparedAttachment, PreparedContent, float]] = []
    original_hashes: dict[Path, str] = {}

    for raw_claim in raw_claims:
        base_dir = demo_path.parent if raw_claim["claim_id"] == "CLM-DEMO-001" else synthetic_path.parent
        ingested = ingest_claim(raw_claim, base_dir, DATA_ROOT)
        assert ingested.status == "success"
        assert ingested.claim is not None
        for attachment in ingested.attachments:
            original_hashes.setdefault(
                attachment.resolved_path,
                sha256(attachment.resolved_path.read_bytes()).hexdigest(),
            )
            started = time.perf_counter()
            content = prepare_attachment(attachment)
            elapsed_ms = (time.perf_counter() - started) * 1000
            prepared_rows.append((ingested.claim.claim_id, attachment, content, elapsed_ms))

    assert len(raw_claims) == 5
    assert len(prepared_rows) == 10
    assert len(original_hashes) == 4
    assert sum(a.classification.file_format == "svg" for _, a, _, _ in prepared_rows) == 6
    assert sum(a.classification.file_format == "txt" for _, a, _, _ in prepared_rows) == 4

    for _, attachment, content, _ in prepared_rows:
        assert content.source_ref == attachment.source_ref
        assert content.source_format == attachment.classification.file_format
        assert content.source_mime_type == attachment.classification.mime_type
        if attachment.classification.file_format == "svg":
            assert content.prepared_format == "png"
            assert content.prepared_mime_type == "image/png"
            assert content.data is not None and content.data.startswith(PNG_SIGNATURE)
            assert content.width is not None and content.height is not None
        else:
            assert content.prepared_format == "txt"
            assert content.text_content

    for path, digest in original_hashes.items():
        assert sha256(path.read_bytes()).hexdigest() == digest


def test_official_svg_preparation_reports_reference_and_dimensions() -> None:
    demo_path = DATA_ROOT / "sample-claim" / "claim.json"
    ingested = ingest_claim(load_claim(demo_path), demo_path.parent, DATA_ROOT)
    assert ingested.claim is not None
    rows = []
    for attachment in ingested.attachments:
        if attachment.classification.file_format == "svg":
            content = prepare_attachment(attachment)
            rows.append((attachment.source_ref, content.width, content.height, len(content.data or b"")))
    assert len(rows) == 3
    assert all(ref.endswith(".svg") and width and height and size for ref, width, height, size in rows)
