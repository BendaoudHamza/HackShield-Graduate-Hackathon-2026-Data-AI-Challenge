"""Cryptographic SHA-256 and pure-NumPy/Pillow perceptual image hashing utilities."""

from __future__ import annotations

import hashlib
import io
from pathlib import Path

import numpy as np
from PIL import Image


def compute_sha256_bytes(data: bytes) -> str:
    """Return hex SHA-256 digest of raw bytes."""
    return hashlib.sha256(data).hexdigest()


def compute_sha256_file(path: Path) -> str:
    """Stream-compute hex SHA-256 digest for a file on disk."""
    h = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _dct_1d_ortho(x: np.ndarray) -> np.ndarray:
    """Pure-NumPy orthonormal Type-II DCT along the last axis (avoids scipy dependency)."""
    n = x.shape[-1]
    k = np.arange(n, dtype=np.float64)[:, None]
    i = np.arange(n, dtype=np.float64)[None, :]
    basis = np.cos(np.pi * (i + 0.5) * k / float(n))
    scale = np.full((n, 1), np.sqrt(2.0 / float(n)), dtype=np.float64)
    scale[0, 0] = np.sqrt(1.0 / float(n))
    mat = scale * basis
    return x @ mat.T


def compute_phash64(image: Image.Image) -> str:
    """Compute a 64-bit perceptual DCT pHash (16-char lowercase hex string)."""
    small = image.convert("L").resize((32, 32), resample=Image.Resampling.LANCZOS)
    pixels = np.asarray(small, dtype=np.float64)
    dct_rows = _dct_1d_ortho(pixels)
    dct_2d = _dct_1d_ortho(dct_rows.T).T
    low_freq = dct_2d[:8, :8].flatten()
    # Exclude DC component at index 0 when computing median sensitivity threshold
    median_ac = float(np.median(low_freq[1:]))
    bits = (low_freq > median_ac).astype(np.uint8)
    val = 0
    for bit in bits:
        val = (val << 1) | int(bit)
    return f"{val:016x}"


def compute_image_hashes(image_bytes: bytes) -> tuple[str, str]:
    """Return (sha256_hex, phash64_hex) for raster image bytes."""
    sha = compute_sha256_bytes(image_bytes)
    with Image.open(io.BytesIO(image_bytes)) as img:
        phash = compute_phash64(img)
    return sha, phash


def hamming_distance_hex(hash_a: str, hash_b: str) -> int:
    """Return bitwise Hamming distance between two equal-length hex digests."""
    if not hash_a or not hash_b or len(hash_a) != len(hash_b):
        return 64
    xor = int(hash_a, 16) ^ int(hash_b, 16)
    return xor.bit_count()
