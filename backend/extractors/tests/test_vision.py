import asyncio
import io
import random
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFilter

from claimshield.agents import AgentRequest, extract_for_request
from extractors.vision import InMemoryFingerprintIndex, VisionAgent, hamming

ROOT = Path(__file__).resolve().parents[3]
SAMPLE = ROOT / "data" / "sample-claim"


def request(asset_id="photo-01", claim_id="CLM-A", source_ref="damage.jpg", source_type="image"):
    return AgentRequest(claim_id=claim_id, asset_id=asset_id, source_type=source_type, source_ref=source_ref)


def run(content: bytes, req=None, index=None):
    return asyncio.run(extract_for_request(VisionAgent(lambda r: content, index), req or request()))


def by_field(result):
    return {e.attributes.field: e for e in result.evidences}


def scene(size=(800, 600), seed=1) -> Image.Image:
    """Synthetic test photo with sharp edges and mid brightness."""
    rnd = random.Random(seed)
    img = Image.new("RGB", size, (120, 125, 130))
    draw = ImageDraw.Draw(img)
    for _ in range(60):
        x, y = rnd.randrange(size[0]), rnd.randrange(size[1])
        w, h = rnd.randrange(20, 160), rnd.randrange(20, 160)
        color = tuple(rnd.randrange(30, 230) for _ in range(3))
        draw.rectangle([x, y, x + w, y + h], fill=color, outline=(0, 0, 0), width=3)
    return img


def encode(img: Image.Image, fmt="JPEG", **kw) -> bytes:
    buf = io.BytesIO()
    img.save(buf, fmt, **kw)
    return buf.getvalue()


def test_sharp_photo_is_usable_and_fingerprinted():
    result = run(encode(scene(), quality=92))

    assert result.agent == "vision" and result.status == "success"
    fields = by_field(result)
    q = fields["image_quality"].attributes.value
    assert q["usable"] is True and q["issues"] == []
    assert (q["width"], q["height"], q["format"]) == (800, 600, "jpeg")
    h = fields["image_hash"].attributes.value
    assert h["algorithm"] == "sha256" and len(h["hash"]) == 64 and len(h["dhash"]) == 16
    assert h["sha256"] == h["hash"]  # read by the Phase 4 worker and coverage
    assert "vehicle_damage" not in fields  # no damage detection in this agent


@pytest.mark.parametrize("make,issue", [
    (lambda: scene().filter(ImageFilter.GaussianBlur(8)), "blurry"),
    (lambda: Image.eval(scene(), lambda v: v // 8), "too_dark"),
    (lambda: Image.eval(scene(), lambda v: 235 + v // 25), "overexposed"),
    (lambda: scene(size=(200, 150)), "low_resolution"),
])
def test_quality_issues_make_partial_low_quality(make, issue):
    result = run(encode(make(), "PNG"))

    assert result.status == "partial" and result.errors == ["low_quality"]
    q = by_field(result)["image_quality"].attributes.value
    assert q["usable"] is False and issue in q["issues"]


def test_exact_duplicate_across_claims():
    index = InMemoryFingerprintIndex()
    photo = encode(scene(), quality=90)
    first = run(photo, request("p1", "CLM-A"), index)
    second = run(photo, request("p9", "CLM-B"), index)

    assert "duplicate_image_match" not in by_field(first)
    match = by_field(second)["duplicate_image_match"]
    value = match.attributes.value
    assert (value["claim_id"], value["evidence_id"], value["similarity"]) == ("CLM-A", "ev-image-p1-image-hash", 1.0)
    assert value["asset_id"] == "p1"
    assert match.attributes.value["exact"] is True
    assert match.attributes.value["same_claim"] is False
    assert match.confidence == 1.0


def test_near_duplicate_after_resize_and_recompression():
    index = InMemoryFingerprintIndex()
    original = scene()
    run(encode(original, quality=95), request("p1", "CLM-A"), index)
    altered = encode(original.resize((640, 480)), quality=60)
    match = by_field(run(altered, request("p2", "CLM-B"), index))["duplicate_image_match"]

    assert match.attributes.value["exact"] is False
    assert match.attributes.value["hamming_distance"] <= 6


def test_output_matches_backend_history_reader():
    """Same parsing as claimshield.fraud.history: hash/algorithm and claim_id/evidence_id/similarity."""
    import re

    index = InMemoryFingerprintIndex()
    first = run(encode(scene()), request("p1", "CLM-A"), index)
    second = run(encode(scene()), request("p2", "CLM-B"), index)
    h = by_field(first)["image_hash"].attributes.value
    assert re.fullmatch(r"[a-fA-F0-9]{16,128}", h.get("hash")) and h.get("algorithm") == "sha256"
    assert re.fullmatch(r"[A-Fa-f0-9]{64}", h.get("sha256"))  # first branch of the history reader
    d = by_field(second)["duplicate_image_match"].attributes.value
    assert isinstance(d["claim_id"], str) and isinstance(d["evidence_id"], str)
    assert type(d["similarity"]) in (int, float) and 0 <= d["similarity"] <= 1
    # The pointer resolves to the earlier image_hash observation.
    assert d["evidence_id"] == by_field(first)["image_hash"].evidence_id


def test_different_photos_and_retries_are_not_duplicates():
    index = InMemoryFingerprintIndex()
    run(encode(scene(seed=1)), request("p1"), index)
    assert "duplicate_image_match" not in by_field(run(encode(scene(seed=2)), request("p2"), index))
    assert "duplicate_image_match" not in by_field(run(encode(scene(seed=1)), request("p1"), index))


def test_hamming():
    assert hamming("ff", "00") == 8 and hamming("abc", "abc") == 0


@pytest.mark.parametrize("name,words", [
    ("damage-left-side.svg", "dommage lateral"),
    ("damage-front-bumper.svg", "sans dommage notable"),
    ("damage-rear-view.svg", "sans dommage notable"),
])
def test_repository_svgs_are_reported_as_synthetic_labels(name, words):
    result = run((SAMPLE / name).read_bytes(), request(source_ref=name))

    assert result.status == "success"
    fields = by_field(result)
    label = fields["image_quality"]
    assert label.attributes.value["synthetic"] is True
    assert label.attributes.extraction_method == "svg_metadata"
    assert words in label.claim
    assert label.source_ref == f"{name}#title"
    assert fields["image_hash"].attributes.value["dhash"] is None
    assert "vehicle_damage" not in fields


def test_same_svg_twice_is_an_exact_duplicate():
    index = InMemoryFingerprintIndex()
    svg = (SAMPLE / "damage-left-side.svg").read_bytes()
    run(svg, request("a1"), index)
    assert by_field(run(svg, request("a2"), index))["duplicate_image_match"].attributes.value["exact"]


def test_svg_with_entities_is_refused():
    bomb = b'<?xml version="1.0"?><!DOCTYPE svg [<!ENTITY a "aaaa">]><svg xmlns="http://www.w3.org/2000/svg"><title>&a;</title></svg>'
    assert run(bomb).errors == ["invalid_input"]


def test_unlabelled_svg_is_partial():
    result = run(b'<svg xmlns="http://www.w3.org/2000/svg"><rect width="1" height="1"/></svg>')
    assert result.status == "partial" and result.errors == ["extraction_failed"]


@pytest.mark.parametrize("content", [b"not an image", encode(scene(), "GIF"), encode(scene())[:200]])
def test_corrupt_or_unsupported_images_fail(content):
    result = run(content)
    assert result.status == "failed" and result.errors == ["invalid_input"]


def test_empty_file_is_low_quality():
    assert run(b"   ").errors == ["low_quality"]


def test_missing_asset_and_wrong_modality():
    def missing(r):
        raise LookupError("missing_document")

    assert asyncio.run(VisionAgent(missing).extract(request())).errors == ["missing_document"]
    wrong = asyncio.run(VisionAgent(lambda r: b"x").extract(request(source_type="pdf")))
    assert wrong.errors == ["invalid_input"]
