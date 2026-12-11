"""pHash: a resized or recompressed copy is caught, a brighter copy stays close, an unrelated photo is far."""

from __future__ import annotations

import io

from PIL import Image, ImageEnhance

from conftest import scene
from vericlaim.agents.photo_hash import KnownPhoto, closest_match, hash_distance, photo_hash


def _hash(jpeg: bytes, resize=None, brightness: float = 1.0) -> str:
    """pHash of a JPEG, after an optional resize and brightness change."""
    img = Image.open(io.BytesIO(jpeg)).convert("RGB")
    if resize:
        img = img.resize(resize)
    return photo_hash(ImageEnhance.Brightness(img).enhance(brightness))


ORIGINAL = _hash(scene(1))


def test_hash_is_16_hex_characters():
    assert len(ORIGINAL) == 16 and int(ORIGINAL, 16) >= 0


def test_distance_is_a_plain_int():
    """A NumPy integer cannot be stored as JSON in Postgres."""
    assert type(hash_distance(ORIGINAL, _hash(scene(2)))) is int


def test_resized_and_recompressed_copy_is_reused():
    """Same picture, half size, JPEG quality 60 (like a messaging app): within the 'reused' limit."""
    assert hash_distance(ORIGINAL, _hash(scene(1, quality=60), resize=(600, 450))) <= 5


def test_brighter_copy_stays_close():
    """A 25% brighter copy stays within the 'similar' limit."""
    assert hash_distance(ORIGINAL, _hash(scene(1), brightness=1.25)) <= 10


def test_unrelated_photos_are_far_apart():
    """Different pictures are far beyond the 'similar' limit."""
    assert all(hash_distance(ORIGINAL, _hash(scene(seed))) > 10 for seed in range(2, 12))


def test_closest_match_levels():
    """The closest known photo wins; its distance decides reused / similar / nothing."""
    known = [KnownPhoto("CLM-A", "a.jpg", "0000000000000000"), KnownPhoto("CLM-B", "b.jpg", "00000000000000ff")]
    reused = closest_match("0000000000000007", known, reused_max=5, similar_max=10)  # 3 bits from a.jpg
    assert (reused.kind, reused.photo.claim_id, reused.distance) == ("reused", "CLM-A", 3)
    closest = closest_match("000000000000003f", known, reused_max=5, similar_max=10)  # 6 bits from a, 2 from b
    assert (closest.kind, closest.photo.claim_id, closest.distance) == ("reused", "CLM-B", 2)
    far = closest_match("ffffffffffffffff", known, reused_max=5, similar_max=10)
    assert far is None
    assert closest_match(ORIGINAL, [], reused_max=5, similar_max=10) is None


def test_similar_level():
    """Between the two limits the match is only 'similar'."""
    match = closest_match("00000000000000ff", [KnownPhoto("CLM-A", "a.jpg", "0000000000000000")], 5, 10)
    assert (match.kind, match.distance) == ("similar", 8)
