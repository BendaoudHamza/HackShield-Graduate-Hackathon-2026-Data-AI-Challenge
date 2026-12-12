"""Step 2, image agent: turn a claim's photos into ev-image-* evidence records.

    real photo   -> damage model: one record per box (level "damage" or "possible"), or one "clear" record;
                    parts model: the panel each box is on, and its side (right fender, front bumper...)
    SVG drawing  -> its text (temporary shortcut for the synthetic dataset)
    pHash        -> "reused" / "similar" (photo of an earlier claim), "duplicate" (same photo twice in this claim)

Pure logic: no database. A photo that cannot be analysed gives an "error" record, never an exception, so a
failing model never stops the pipeline (the claim then goes to a person).
"""

from __future__ import annotations

import io
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

from PIL import Image, ImageOps, UnidentifiedImageError

from vericlaim.agents.detector import DamageDetector, Detection
from vericlaim.agents.panels import PanelHit, PanelLocator
from vericlaim.agents.photo_hash import HASH_BITS, KnownPhoto, PhotoMatch, closest_match, photo_hash
from vericlaim.agents.svg_reader import read_svg
from vericlaim.evidence import Evidence, evidence_id

if TYPE_CHECKING:
    from vericlaim.config import Settings

SKIPPED_SLOTS = frozenset({"number_plate"})  # shows no damage; reading plates is not part of this step
_SLOT_LABELS = {"damage_closeup": "damage close-up", "whole_car": "whole-car photo"}
_DAMAGE_WORDS = {"dent": "a dent", "scratch": "a scratch", "crack": "a crack", "shattered_glass": "shattered glass",
                 "broken_lamp": "a broken lamp", "flat_tire": "a flat tire"}
_BAD_IMAGE = (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError)


@dataclass(frozen=True)
class ImageFile:
    """One usable image of a claim. `slot` names it in the evidence ids: the portal slot (damage_closeup,
    whole_car, number_plate) or, for dataset files, the file name without its extension. `low_quality` holds the
    step 1 note of a photo analysed although it is low quality (too small); every record of the photo repeats it.
    """

    path: str
    slot: str
    kind: Literal["photo", "svg"]
    content: bytes
    low_quality: str | None = None

    @property
    def label(self) -> str:
        """How the photo is named in a sentence: "damage close-up", or "photo damage-left-side"."""
        return _SLOT_LABELS.get(self.slot, f"photo {self.slot}")


@dataclass(frozen=True)
class AgentConfig:
    """The thresholds of the image agent (see Settings for what each one means)."""

    conf_possible: float = 0.25
    conf_confirmed: float = 0.5
    clear_confidence: float = 0.5
    svg_confidence: float = 0.5
    reused_max: int = 5
    similar_max: int = 10
    panel_min_share: float = 0.5

    @classmethod
    def from_settings(cls, settings: Settings) -> AgentConfig:
        """Read the thresholds from the backend settings (VERICLAIM_* environment variables)."""
        return cls(conf_possible=settings.damage_conf_possible, conf_confirmed=settings.damage_conf_confirmed,
                   clear_confidence=settings.clear_confidence, svg_confidence=settings.svg_confidence,
                   reused_max=settings.phash_reused_max, similar_max=settings.phash_similar_max,
                   panel_min_share=settings.panel_min_share)


@dataclass
class ImageReport:
    """What the agent found for one claim: the records, the pHash of each photo (stored with the file so later
    claims can be compared with it) and the error messages.
    """

    evidences: list[Evidence] = field(default_factory=list)
    hashes: dict[str, str] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)

    def fail(self, file: ImageFile, reason: str) -> None:
        """Record that one image could not be analysed."""
        self.errors.append(f"{file.path}: {reason}")
        self.evidences.append(_record(file, "error", claim=f"The {file.label} could not be analysed: {reason}.",
                                      confidence=0.0, attributes={"error": reason}))


def analyse_images(files: Iterable[ImageFile], detector: DamageDetector, earlier: Iterable[KnownPhoto],
                   config: AgentConfig, locator: PanelLocator | None = None) -> ImageReport:
    """Analyse the images of one claim. `earlier` holds the photos of earlier claims, to find reused photos.
    Without a `locator`, the damage records do not say which panel the damage is on.
    """
    report = ImageReport()
    earlier = list(earlier)
    seen: list[KnownPhoto] = []  # photos of this claim analysed so far, to find duplicates
    for file in files:
        if file.slot in SKIPPED_SLOTS:
            continue
        if file.kind == "svg":
            _analyse_svg(file, config, report)
        else:
            _analyse_photo(file, detector, locator, earlier, seen, config, report)
    return report


def _analyse_svg(file: ImageFile, config: AgentConfig, report: ImageReport) -> None:
    """Read the drawing's text and write one "damage" or "clear" record."""
    reading = read_svg(file.content)
    if reading is None:
        report.fail(file, "the drawing has no title or description")
        return
    level = "damage" if reading.damaged else "clear"
    attributes = {"method": "svg_text", "level": level}
    if reading.zone:
        attributes["zone"] = reading.zone
    report.evidences.append(_record(file, level, claim=reading.text, confidence=config.svg_confidence,
                                    attributes=attributes))


def _analyse_photo(file: ImageFile, detector: DamageDetector, locator: PanelLocator | None,
                   earlier: list[KnownPhoto], seen: list[KnownPhoto], config: AgentConfig,
                   report: ImageReport) -> None:
    """Hash the photo (reused / duplicate checks), run the damage model on it, then the panel model on its boxes."""
    try:
        image = _open_rgb(file.content)
    except _BAD_IMAGE as exc:
        report.fail(file, f"the photo could not be opened ({type(exc).__name__})")
        return

    phash = photo_hash(image)
    report.hashes[file.path] = phash
    report.evidences.extend(_hash_records(file, phash, earlier, seen, config))
    seen.append(KnownPhoto(claim_id="", path=file.path, phash=phash))

    try:
        detections = detector.detect(image, config.conf_possible)
    except Exception as exc:  # noqa: BLE001 - any model failure becomes an error record (pipeline rule 5)
        report.fail(file, f"the damage model failed ({type(exc).__name__}: {exc})")
        return
    hits = None
    if detections and locator is not None:
        try:
            hits = locator.locate(image, [d.box for d in detections])
        except Exception as exc:  # noqa: BLE001 - the damage records stay, without their panel
            report.errors.append(f"{file.path}: the panel model failed ({type(exc).__name__}: {exc})")
    report.evidences.extend(_damage_records(file, detections, detector.name, image.size, config, hits,
                                            locator.name if hits is not None else None))


def _open_rgb(content: bytes) -> Image.Image:
    """Open a photo upright (phones store the rotation in EXIF) and in RGB, as the model expects."""
    with Image.open(io.BytesIO(content)) as img:
        return ImageOps.exif_transpose(img).convert("RGB")


def _damage_records(file: ImageFile, detections: list[Detection], model: str, size: tuple[int, int],
                    config: AgentConfig, hits: list[PanelHit | None] | None = None,
                    panel_model: str | None = None) -> list[Evidence]:
    """One record per box, numbered per damage type. No box at all gives one "clear" record. `hits` holds the
    panel under each box when the panel model ran; a panel covering less than `panel_min_share` of the box is
    not trusted, and the record then has `panel` = None. Every part the box touches is kept in `parts`.
    """
    common = {"method": "yolo", "model": model, "image_size": list(size)}
    if not detections:
        return [_record(file, "clear", claim=f"No damage is visible on the {file.label}.",
                        confidence=config.clear_confidence, attributes={**common, "level": "clear"})]
    numbers: Counter[str] = Counter()
    records = []
    for i, det in enumerate(detections):
        numbers[det.damage_type] += 1
        confirmed = det.score >= config.conf_confirmed
        verb = "shows" if confirmed else "may show"
        words = _DAMAGE_WORDS.get(det.damage_type, det.damage_type.replace("_", " "))
        attributes = {**common, "level": "damage" if confirmed else "possible", "damage_type": det.damage_type,
                      "box_px": list(det.box)}
        if hits is not None:
            hit = hits[i] if hits[i] is not None and hits[i].share >= config.panel_min_share else None
            attributes.update(_panel_attributes(hit, panel_model))
            parts = list(hits[i].parts) if hits[i] is not None else []
            attributes["parts"] = parts
            if hit is not None:
                words += f" on the {f'{hit.side} ' if hit.side else ''}{hit.panel.replace('-', ' ')}"
            others = [_part_words(p) for p in parts if hit is None or p != _part_name(hit)]
            if others:
                words += f"{', also touching' if hit is not None else ' touching'} the {', '.join(others)}"
        records.append(_record(file, det.damage_type, numbers[det.damage_type],
                               claim=f"The {file.label} {verb} {words}.", confidence=det.score,
                               attributes=attributes))
    return records


def _part_name(hit: PanelHit) -> str:
    """The parts model's name of a panel: 'left_fender', 'hood'."""
    return f"{hit.side}_{hit.panel}" if hit.side else hit.panel


def _part_words(name: str) -> str:
    """'left_fender' -> 'left fender', 'front-bumper' -> 'front bumper'."""
    return name.replace("_", " ").replace("-", " ")


def _panel_attributes(hit: PanelHit | None, panel_model: str | None) -> dict:
    """The panel attributes of a damage record: the panel, its side and how far to trust them, or `panel` = None."""
    if hit is None:
        return {"panel": None, "panel_model": panel_model}
    return {"panel": hit.panel, "side": hit.side, "panel_share": hit.share, "panel_score": hit.score,
            "panel_model": panel_model}


def _hash_records(file: ImageFile, phash: str, earlier: list[KnownPhoto], seen: list[KnownPhoto],
                  config: AgentConfig) -> list[Evidence]:
    """A "duplicate" record when this claim already has the same photo, and a "reused" or "similar" record when
    an earlier claim has a close one.
    """
    records = []
    twin = closest_match(phash, seen, config.reused_max, config.reused_max)
    if twin is not None:
        records.append(_record(file, "duplicate", claim=f"This photo is the same as {twin.photo.path}.",
                               confidence=1.0, attributes={"same_as": twin.photo.path, "distance": twin.distance}))
    match = closest_match(phash, earlier, config.reused_max, config.similar_max)
    if match is not None:
        records.append(_match_record(file, phash, match))
    return records


def _match_record(file: ImageFile, phash: str, match: PhotoMatch) -> Evidence:
    """The record for a photo close to a photo of an earlier claim."""
    other = match.photo
    verb = "matches" if match.kind == "reused" else "looks similar to"
    return _record(
        file, match.kind,
        claim=f"The {file.label} {verb} a photo of claim {other.claim_id} ({match.distance}/{HASH_BITS} bits differ).",
        confidence=round(1 - match.distance / HASH_BITS, 3),
        attributes={"other_claim_id": other.claim_id, "other_path": other.path, "distance": match.distance,
                    "phash": phash},
    )


def _record(file: ImageFile, *id_parts: str | int, claim: str, confidence: float, attributes: dict) -> Evidence:
    """Build an ev-image-<slot>-<...> record that points to the file, flagged when the photo is low quality."""
    if file.low_quality:
        attributes = {**attributes, "photo_quality": "low", "quality_note": file.low_quality}
    return Evidence(evidence_id=evidence_id("image", file.slot, *id_parts), source_type="image",
                    source_ref=file.path, claim=claim, confidence=confidence, attributes=attributes)
