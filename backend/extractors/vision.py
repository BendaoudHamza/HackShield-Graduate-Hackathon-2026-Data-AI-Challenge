"""Vision agent: image quality, fingerprints, duplicates and synthetic SVG labels.

Quality, fingerprint and SVG checks are deterministic. Damage detection is
optional and pluggable (extractors.damage.DamageDetector). Without a detector
the agent never emits vehicle_damage. With one, it reports the model output
only, and only for usable raster photos. Segmentation masks are not produced
(mask_ref is null).

Raster images (JPEG, PNG, WebP):
  - image_quality: resolution, sharpness (Laplacian variance), brightness and
    usable/issue flags. Unusable images return "partial" with "low_quality".
  - image_hash: {"sha256", "dhash" (64-bit difference hash), "hash", "algorithm"}.
    The backend reads sha256/dhash (Phase 4 worker, coverage) and hash/algorithm
    (generic history reader); both are kept so every consumer works.
  - duplicate_image_match: emitted only when a fingerprint index reports an
    earlier image within the Hamming threshold. A duplicate is a reason for
    review, never proof of fraud.

SVG files are synthetic illustrations in this repository. They are not
rasterized. The agent reports their embedded <title>/<desc> labels as a
"synthetic illustration label" with extraction_method "svg_metadata", plus an
exact SHA-256 fingerprint. Labels are author-written text, not detections.

Thresholds are fixed heuristics, not calibrated. See docs/EXTRACTION.md.
"""

from __future__ import annotations

import hashlib
import io
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Protocol

from PIL import Image, ImageFilter, ImageOps, ImageStat, UnidentifiedImageError
from pydantic import ValidationError

from claimshield.agents import AgentRequest, AgentResult, Observation

from ._common import AssetLoader, Run, load, slug
from .damage import DamageDetector, DetectorOutputInvalid, DetectorUnavailable

QUALITY_METHOD = "pillow_metrics"
HASH_METHOD = "sha256_dhash"
SVG_METHOD = "svg_metadata"
# Fixed confidence for "no damage found": a model missing damage is weaker evidence
# than a model seeing it. Heuristic, not calibrated.
NO_DAMAGE_CONFIDENCE = 0.6

MIN_SHORT_SIDE_PX = 320
MIN_SHARPNESS = 60.0  # Laplacian variance on a 1024 px grayscale copy
MIN_BRIGHTNESS = 40.0  # mean gray level, 0-255
MAX_BRIGHTNESS = 225.0
MAX_PIXELS = 40_000_000  # refuse decompression bombs
DUPLICATE_MAX_DISTANCE = 6  # of 64 dHash bits

Image.MAX_IMAGE_PIXELS = MAX_PIXELS


@dataclass(frozen=True)
class Fingerprint:
    claim_id: str
    asset_id: str
    sha256: str
    dhash: str | None  # 16 hex chars, None for SVG


@dataclass(frozen=True)
class Match:
    fingerprint: Fingerprint
    distance: int  # 0 = identical perceptual hash


class FingerprintIndex(Protocol):
    """Storage of image fingerprints. Developer A owns the persistent table
    (image_fingerprints); InMemoryFingerprintIndex serves tests and demos."""

    def find(self, fp: Fingerprint) -> list[Match]: ...

    def add(self, fp: Fingerprint) -> None: ...


def hamming(a: str, b: str) -> int:
    return bin(int(a, 16) ^ int(b, 16)).count("1")


class InMemoryFingerprintIndex:
    def __init__(self) -> None:
        self._items: list[Fingerprint] = []

    def find(self, fp: Fingerprint) -> list[Match]:
        matches = []
        for other in self._items:
            if (other.claim_id, other.asset_id) == (fp.claim_id, fp.asset_id):
                continue  # a retry of the same asset is not a duplicate
            if other.sha256 == fp.sha256:
                matches.append(Match(other, 0))
            elif fp.dhash and other.dhash:
                d = hamming(fp.dhash, other.dhash)
                if d <= DUPLICATE_MAX_DISTANCE:
                    matches.append(Match(other, d))
        return sorted(matches, key=lambda m: m.distance)

    def add(self, fp: Fingerprint) -> None:
        if fp not in self._items:
            self._items.append(fp)


def dhash(image: Image.Image) -> str:
    """64-bit difference hash: robust to resizing and recompression."""
    small = ImageOps.exif_transpose(image).convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    px = small.tobytes()  # one byte per pixel in mode L
    bits = 0
    for row in range(8):
        for col in range(8):
            bits = (bits << 1) | (px[row * 9 + col] > px[row * 9 + col + 1])
    return f"{bits:016x}"


def quality_metrics(image: Image.Image) -> dict:
    image = ImageOps.exif_transpose(image)
    width, height = image.size
    gray = image.convert("L")
    gray.thumbnail((1024, 1024))
    lap = gray.filter(ImageFilter.Kernel((3, 3), [0, 1, 0, 1, -4, 1, 0, 1, 0], scale=1, offset=128))
    sharpness = round(ImageStat.Stat(lap).var[0], 1)
    brightness = round(ImageStat.Stat(gray).mean[0], 1)
    issues = []
    if min(width, height) < MIN_SHORT_SIDE_PX:
        issues.append("low_resolution")
    if sharpness < MIN_SHARPNESS:
        issues.append("blurry")
    if brightness < MIN_BRIGHTNESS:
        issues.append("too_dark")
    if brightness > MAX_BRIGHTNESS:
        issues.append("overexposed")
    return {
        "width": width,
        "height": height,
        "sharpness": sharpness,
        "brightness": brightness,
        "usable": not issues,
        "issues": issues,
    }


_SVG_NS = re.compile(r"^\{[^}]*\}")


def svg_labels(content: bytes) -> dict[str, str] | None:
    """Return {"title", "desc"} from an SVG, or None if it is not a safe SVG."""
    head = content[:4096].lower()
    if b"<!doctype" in head or b"<!entity" in content.lower():
        return None  # no DTDs or entities in untrusted XML
    try:
        root = ET.fromstring(content)
    except ET.ParseError:
        return None
    if _SVG_NS.sub("", root.tag) != "svg":
        return None
    labels = {}
    for child in root:
        tag = _SVG_NS.sub("", child.tag)
        if tag in ("title", "desc") and tag not in labels and (child.text or "").strip():
            labels[tag] = " ".join(child.text.split())[:500]
    return labels


def evidence_id(asset_id: str, field: str) -> str:
    return f"ev-image-{slug(asset_id)}-{slug(field)}"


def _looks_like_svg(content: bytes) -> bool:
    head = content[:1024].lstrip().lower()
    return head.startswith(b"<svg") or (head.startswith(b"<?xml") and b"<svg" in head)


class VisionAgent:
    agent = "vision"

    def __init__(self, loader: AssetLoader, index: FingerprintIndex | None = None,
                 detector: DamageDetector | None = None) -> None:
        self._loader = loader
        self._index = index
        self._detector = detector

    async def extract(self, request: AgentRequest) -> AgentResult:
        run = Run("vision")
        if request.source_type != "image":
            return run.fail("invalid_input")
        content = load(self._loader, request, run)
        if content is None:
            return run.finish()
        if not content.strip():
            return run.fail("low_quality")

        def emit(field: str, value, claim: str, confidence: float, method: str, locator: str = "",
                 suffix: str = "", **extra) -> None:
            try:
                run.evidences.append(Observation(
                    evidence_id=evidence_id(request.asset_id, field + suffix),
                    source_type="image",
                    source_ref=request.source_ref + locator,
                    claim=claim,
                    confidence=confidence,
                    attributes={"field": field, "value": value, "extraction_method": method, **extra},
                ))
            except ValidationError:
                run.error("extraction_failed")

        sha = hashlib.sha256(content).hexdigest()

        if _looks_like_svg(content):
            labels = svg_labels(content)
            if labels is None:
                return run.fail("invalid_input")
            if labels:
                text = " — ".join(labels[k] for k in ("title", "desc") if k in labels)
                emit("image_quality", {"synthetic": True, "format": "svg", "labels": labels},
                     f"Synthetic illustration labelled: {text}", 1.0, SVG_METHOD, "#title")
            fp = Fingerprint(request.claim_id, request.asset_id, sha, None)
            emit("image_hash", {"sha256": sha, "dhash": None, "hash": sha, "algorithm": "sha256"},
                 "Exact fingerprint of the SVG file.", 1.0, HASH_METHOD)
            self._check_duplicates(fp, emit)
            if not labels:
                run.error("extraction_failed")  # an unlabelled SVG tells us nothing
            return run.finish()

        try:
            with Image.open(io.BytesIO(content)) as image:
                if image.format not in {"JPEG", "PNG", "WEBP"}:
                    return run.fail("invalid_input")
                image.load()
                metrics = quality_metrics(image)
                metrics["format"] = image.format.lower()
                perceptual = dhash(image)
                # Only usable photos go to the detector: a blurry or dark image
                # invites hallucinated damage.
                to_detect = image.copy() if self._detector and metrics["usable"] else None
        except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError, ValueError):
            return run.fail("invalid_input")

        if metrics["usable"]:
            claim = f"Image is usable ({metrics['width']}x{metrics['height']} px)."
        else:
            claim = f"Image quality issues: {', '.join(metrics['issues'])}."
            run.error("low_quality")
        emit("image_quality", metrics, claim, 1.0, QUALITY_METHOD)

        fp = Fingerprint(request.claim_id, request.asset_id, sha, perceptual)
        emit("image_hash", {"sha256": sha, "dhash": perceptual, "hash": sha, "algorithm": "sha256"},
             "Fingerprint of the image file.", 1.0, HASH_METHOD)
        self._check_duplicates(fp, emit)
        if to_detect is not None:
            await self._detect(to_detect, run, emit)
        return run.finish()

    async def _detect(self, image: Image.Image, run: Run, emit) -> None:
        try:
            output = await self._detector.detect(image)
        except DetectorUnavailable:
            run.error("model_unavailable")
            return
        except DetectorOutputInvalid:
            run.error("schema_invalid")
            return
        run.used_model(output.model)
        if output.rejected:
            run.error("schema_invalid")  # some boxes were invalid and dropped
        if not output.vehicle_visible:
            run.error("extraction_failed")  # no vehicle: nothing to assess
            return
        if not output.detections:
            emit("vehicle_damage", {"damage_detected": False},
                 f"The damage model ({output.model}) found no visible damage.",
                 NO_DAMAGE_CONFIDENCE, output.method, model=output.model)
            return
        for n, d in enumerate(output.detections, start=1):
            part = d.vehicle_part.replace("_", " ")
            emit(
                "vehicle_damage",
                {
                    "damage_detected": True,
                    "damage_type": d.damage_type,
                    "vehicle_part": d.vehicle_part,
                    "severity": d.severity,
                    "bbox": list(d.bbox),
                    "mask_ref": None,
                },
                f"The damage model ({output.model}) reports a {d.severity} "
                f"{d.damage_type.replace('_', ' ')} on the {part}.",
                d.confidence, output.method, locator=f"#damage-{n}", suffix=f"-{n}",
                model=output.model,
            )

    def _check_duplicates(self, fp: Fingerprint, emit) -> None:
        if self._index is None:
            return
        matches = self._index.find(fp)
        self._index.add(fp)
        if not matches:
            return
        best = matches[0]
        other = best.fingerprint
        same_claim = other.claim_id == fp.claim_id
        where = "in this claim" if same_claim else f"in claim {other.claim_id}"
        kind = "An identical" if best.distance == 0 else "A near-identical"
        exact = other.sha256 == fp.sha256
        similarity = 1.0 if exact else round(1 - best.distance / 64, 4)
        emit(
            "duplicate_image_match",
            {
                # Keys read by the backend history check (docs/PHASE3.md): the
                # earlier claim and its image_hash observation, plus a similarity.
                "claim_id": other.claim_id,
                "evidence_id": evidence_id(other.asset_id, "image_hash"),
                "similarity": similarity,
                # Extra context for investigators.
                "asset_id": other.asset_id,
                "hamming_distance": best.distance,
                "exact": exact,
                "same_claim": same_claim,
                "match_count": len(matches),
            },
            f"{kind} image was already submitted {where} (asset {other.asset_id}).",
            similarity,
            HASH_METHOD,
        )
