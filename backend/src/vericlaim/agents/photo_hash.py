"""Perceptual hash (pHash): spot a photo sent again after a resize, a recompression or a small colour change.

The hash is 64 bits. Two photos are compared by counting the bits that differ (the distance): 0 means the same
picture, about 32 means unrelated pictures. Crops, rotations, filters and screenshots are not caught.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

import imagehash

if TYPE_CHECKING:
    from PIL.Image import Image

HASH_BITS = 64


@dataclass(frozen=True)
class KnownPhoto:
    """A photo already seen, with the claim it belongs to and its pHash (16 hex characters)."""

    claim_id: str
    path: str
    phash: str


@dataclass(frozen=True)
class PhotoMatch:
    """The closest known photo: 'reused' (near-identical) or 'similar' (a note for the reviewer)."""

    kind: Literal["reused", "similar"]
    photo: KnownPhoto
    distance: int


def photo_hash(image: Image) -> str:
    """Return the 64-bit pHash of a photo, as 16 hex characters."""
    return str(imagehash.phash(image))


def hash_distance(a: str, b: str) -> int:
    """Number of bits (0 to 64) that differ between two pHashes."""
    return int(imagehash.hex_to_hash(a) - imagehash.hex_to_hash(b))  # imagehash returns a NumPy int: not JSON-safe


def closest_match(phash: str, known: Iterable[KnownPhoto], reused_max: int, similar_max: int) -> PhotoMatch | None:
    """Compare a pHash with the known photos and return the closest one: 'reused' up to `reused_max` bits,
    'similar' up to `similar_max` bits, otherwise None.
    """
    scored = ((hash_distance(phash, photo.phash), photo) for photo in known)
    best = min(scored, key=lambda pair: pair[0], default=None)
    if best is None or best[0] > similar_max:
        return None
    distance, photo = best
    return PhotoMatch(kind="reused" if distance <= reused_max else "similar", photo=photo, distance=distance)
