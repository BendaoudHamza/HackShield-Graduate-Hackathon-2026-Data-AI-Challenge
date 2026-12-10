"""Perceptual hash (dHash) + cross-claim photo-reuse registry (innovation #4)."""
from __future__ import annotations

from pathlib import Path

from PIL import Image

HAMMING_MAX = 4  # <= 4 differing bits out of 64 = same photo (resized / recompressed)


def dhash(path: Path, size: int = 8) -> int:
    with Image.open(path) as im:
        im.draft("L", (size * 16, size * 16))
        g = im.convert("L").resize((size + 1, size), Image.Resampling.LANCZOS)
    px = list(g.get_flattened_data() if hasattr(g, "get_flattened_data") else g.getdata())
    bits = 0
    for r in range(size):
        for c in range(size):
            bits = (bits << 1) | (px[r * (size + 1) + c] > px[r * (size + 1) + c + 1])
    return bits


def hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


class PhotoRegistry:
    """Remembers photo hashes seen in a batch. A photo already attached to ANOTHER claim is a strong signal."""

    def __init__(self) -> None:
        self._seen: list[tuple[int, str]] = []

    def check_and_add(self, h: int, claim_id: str) -> list[str]:
        others = sorted({cid for hh, cid in self._seen if cid != claim_id and hamming(h, hh) <= HAMMING_MAX})
        if (h, claim_id) not in self._seen:
            self._seen.append((h, claim_id))
        return others
