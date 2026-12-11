"""Unit and integration tests for the multimodal image specialist agent."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

from backend.agents.image_agent import analyze_image
from backend.schemas import EvidenceItem

REPO_ROOT = Path(__file__).resolve().parent.parent
_ENGLISH_LABELS = {
    "broken_glass",
    "missing_part",
    "broken_light",
    "puncture",
    "paint_scratch",
    "tear_crack",
    "dent",
}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("filename", "expected_zone", "expected_type"),
    [
        ("damage-left-side.svg", "portiere avant gauche", "lateral_impact"),
        ("damage-front-bumper.svg", "pare-chocs avant", "no_visible_damage"),
        ("damage-rear-view.svg", "arriere", "no_visible_damage"),
    ],
)
async def test_starter_svgs_parsed_without_hardcoded_claim_ids(
    filename: str,
    expected_zone: str,
    expected_type: str,
) -> None:
    svg_path = REPO_ROOT / "data" / "sample-claim" / filename
    items, err = await analyze_image("CLM-ARBITRARY-999", str(svg_path))

    assert err is None
    assert len(items) == 1
    item = items[0]
    assert isinstance(item, EvidenceItem)
    assert item.evidence_id == "ev-img-svg-damage"
    assert item.source_type == "image"
    assert item.source_ref == filename
    assert item.confidence == 0.85
    assert item.attributes["parser"] == "svg"
    assert item.attributes["damage_zone"] == expected_zone
    assert item.attributes["damage_type"] == expected_type


@pytest.mark.asyncio
async def test_missing_and_nonexistent_image_paths() -> None:
    assert await analyze_image("CLM-ANY-1", None) == ([], None)
    assert await analyze_image("CLM-ANY-1", "   ") == ([], None)
    assert await analyze_image("CLM-ANY-1", "does-not-exist-12345.jpg") == (
        [],
        "extraction_failed",
    )


@pytest.mark.asyncio
async def test_corrupt_blurred_and_tiny_images_return_low_quality(
    tmp_path: Path,
) -> None:
    corrupt_path = tmp_path / "corrupt.jpg"
    corrupt_path.write_bytes(b"not-a-valid-jpeg-payload")
    assert await analyze_image("CLM-CORRUPT", str(corrupt_path)) == ([], "low_quality")

    tiny_path = tmp_path / "tiny.png"
    cv2.imwrite(str(tiny_path), np.zeros((32, 32, 3), dtype=np.uint8))
    assert await analyze_image("CLM-TINY", str(tiny_path)) == ([], "low_quality")

    # Smooth low-variance gradient image fails Laplacian blur gate (< 50.0)
    blurred_path = tmp_path / "blurred.png"
    smooth = np.full((256, 256, 3), 128, dtype=np.uint8)
    blurred = cv2.GaussianBlur(smooth, (15, 15), 5.0)
    cv2.imwrite(str(blurred_path), blurred)
    assert await analyze_image("CLM-BLUR", str(blurred_path)) == ([], "low_quality")


@pytest.mark.asyncio
async def test_real_onnx_yolov8n_inference_and_forensics(tmp_path: Path) -> None:
    val_img = REPO_ROOT / "results" / "vision" / "val_batch0_pred.jpg"
    if not val_img.is_file():
        # Crisp synthetic checkerboard passes blur gate if validation batch image is absent
        grid = np.indices((256, 256)).sum(axis=0) % 2
        crisp = np.stack([(grid * 255).astype(np.uint8)] * 3, axis=-1)
        val_img = tmp_path / "crisp_test.png"
        cv2.imwrite(str(val_img), crisp)

    items, err = await analyze_image("CLM-YOLO-REAL", str(val_img))
    assert len(items) == 1
    item = items[0]
    assert isinstance(item, EvidenceItem)
    assert item.source_type == "image"
    assert item.attributes["parser"] == "yolov8n_onnx"
    assert isinstance(item.attributes["dhash"], str)
    assert len(item.attributes["dhash"]) == 16
    assert isinstance(item.attributes["has_exif"], bool)
    assert item.attributes["blur_score"] >= 50.0
    assert item.attributes["inference_ms"] > 0.0

    detections = item.attributes["detections"]
    print(
        f"\n[YOLOv8n ONNX CPU] image={val_img.name} "
        f"inference_ms={item.attributes['inference_ms']:.2f} "
        f"detections={len(detections)}"
    )

    if detections:
        assert err is None
        assert item.evidence_id == "ev-img-yolo-01"
        for det in detections:
            assert det["label"] in _ENGLISH_LABELS
            assert 0.0 < det["confidence"] <= 1.0
            assert len(det["bbox_xyxy"]) == 4
    else:
        assert err == "needs_human_review"
        assert item.confidence == 0.30


@pytest.mark.asyncio
async def test_zero_detection_crisp_raster_requires_human_review(
    tmp_path: Path,
) -> None:
    # Crisp high-frequency checkerboard passes blur gate but contains no vehicle damage
    yy, xx = np.indices((256, 256))
    pattern = (((yy // 8) + (xx // 8)) % 2 * 255).astype(np.uint8)
    crisp_path = tmp_path / "crisp_no_damage.png"
    cv2.imwrite(str(crisp_path), np.stack([pattern] * 3, axis=-1))

    items, err = await analyze_image("CLM-NODMG", str(crisp_path))
    assert err == "needs_human_review"
    assert len(items) == 1
    assert items[0].evidence_id == "ev-img-yolo-none"
    assert items[0].confidence == 0.30
    assert items[0].attributes["detections"] == []
