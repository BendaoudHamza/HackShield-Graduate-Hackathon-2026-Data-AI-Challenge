"""VehiDE dataset adapter for image-agent evaluation.

The dataset is downloaded locally (see ``data/vehide/README.md``) and never committed.
Annotation files describe damage regions per image; the loader tolerates the exact JSON
envelope because the dataset ships several annotation revisions.

Without the optional vision backend or without the downloaded images, evaluation
returns a skipped result with the reason instead of failing — the prototype stays
runnable on the synthetic pack alone.
"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from vericlaim.agents.image_agent_photo import process_photo
from vericlaim.config import Settings
from vericlaim.contracts.claim import Attachment, AttachmentKind
from vericlaim.persistence import ImageCache

_IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}


class VehideImage(BaseModel):
    """One dataset image with its annotation-derived label."""

    model_config = ConfigDict(extra="forbid")

    path: Path
    damaged: bool


class VehideSubset(BaseModel):
    """A stratified subset: damaged first, then clean images."""

    model_config = ConfigDict(extra="forbid")

    root: Path
    images: list[VehideImage] = Field(default_factory=list)
    annotation_files: list[str] = Field(default_factory=list)


class VehideEvaluation(BaseModel):
    """Image-agent metrics on the VehiDE subset, or the skip reason."""

    model_config = ConfigDict(extra="forbid")

    images: int = 0
    damaged_found: int = 0
    clean_flagged: int = 0
    detection_rate: float = 0.0
    false_positive_rate: float = 0.0
    skipped_reason: str | None = None
    notes: list[str] = Field(default_factory=list)


def find_dataset(root: Path) -> Path | None:
    """Locate the extracted dataset (``image/`` directory) under ``root``."""
    for candidate in (root / "vehide", root):
        if (candidate / "image").is_dir():
            return candidate
    return None


def _damage_index(
    dataset: Path,
    annotation_name: str | None = None,
) -> tuple[dict[str, bool], list[str]]:
    if annotation_name and (dataset / annotation_name).is_file():
        annotation_paths = [dataset / annotation_name]
    else:
        annotation_paths = sorted(dataset.glob("*annos*.json"))
    index: dict[str, bool] = {}
    names: list[str] = []
    for annotation_path in annotation_paths:
        payload = json.loads(annotation_path.read_text(encoding="utf-8"))
        names.append(annotation_path.name)
        if not isinstance(payload, dict):
            continue
        for filename, metadata in payload.items():
            damaged = False
            if isinstance(metadata, dict):
                damaged = bool(metadata.get("regions"))
            index[Path(filename).name] = damaged
    return index, names


def _image_paths(base_dir: Path) -> list[Path]:
    """Every image under ``base_dir``, tolerating the dataset's nested layout."""
    return sorted(
        path
        for path in base_dir.rglob("*")
        if path.is_file() and path.suffix.lower() in _IMAGE_SUFFIXES
    )


def load_subset(
    root: Path,
    limit_per_class: int = 30,
    split: str = "train",
) -> VehideSubset:
    """Load a balanced subset of damaged and clean images for one split."""
    dataset = find_dataset(root)
    if dataset is None:
        raise FileNotFoundError(f"VehiDE images not found under {root}")
    if split == "val":
        base_dir = dataset / "validation"
        annotation_name = "0Val_via_annos.json"
    else:
        base_dir = dataset / "image"
        annotation_name = "0Train_via_annos.json"
    if not base_dir.is_dir():
        raise FileNotFoundError(f"VehiDE {split} images not found under {dataset}")
    index, annotation_files = _damage_index(dataset, annotation_name)
    damaged: list[VehideImage] = []
    clean: list[VehideImage] = []
    for image_path in _image_paths(base_dir):
        entry = VehideImage(
            path=image_path,
            damaged=index.get(image_path.name, False),
        )
        if entry.damaged:
            if len(damaged) < limit_per_class:
                damaged.append(entry)
        elif len(clean) < limit_per_class:
            clean.append(entry)
        if len(damaged) >= limit_per_class and len(clean) >= limit_per_class:
            break
    return VehideSubset(
        root=dataset,
        images=damaged + clean,
        annotation_files=annotation_files,
    )


def evaluate(
    root: Path,
    settings: Settings,
    limit_per_class: int = 30,
    split: str = "train",
) -> VehideEvaluation:
    """Run the photo assessor over a subset and report detection metrics."""
    try:
        subset = load_subset(root, limit_per_class, split=split)
    except FileNotFoundError as exc:
        return VehideEvaluation(skipped_reason=str(exc))

    damaged_total = damaged_hit = clean_total = clean_flagged = 0
    detection_failures = 0
    cache = ImageCache(settings.var_dir / "vericlaim.db")
    try:
        for index, item in enumerate(subset.images):
            attachment = Attachment(
                path=item.path,
                relative_path=item.path.name,
                kind=AttachmentKind.IMAGE,
                exists=True,
                size_bytes=item.path.stat().st_size,
            )
            # The first call includes the one-off model load on CPU; give it a
            # generous budget, then apply the configured per-image timeout.
            timeout = 300.0 if index == 0 else settings.image_detect_timeout_s
            result = process_photo(
                attachment,
                set(),
                timeout_s=timeout,
                cache=cache,
                model_path=settings.image_model_path or None,
                confidence=settings.image_detect_confidence,
            )
            if result.issues:
                code = result.issues[0].code
                if code == "vision_backend_unavailable":
                    return VehideEvaluation(
                        skipped_reason=(
                            "vision backend unavailable; install the [vision] "
                            "extra and rerun"
                        )
                    )
                detection_failures += 1
                if item.damaged:
                    damaged_total += 1
                else:
                    clean_total += 1
                continue
            detected = bool(result.findings)
            if item.damaged:
                damaged_total += 1
                damaged_hit += int(detected)
            else:
                clean_total += 1
                clean_flagged += int(detected)
    finally:
        cache.close()

    notes: list[str] = []
    if clean_total == 0:
        notes.append(
            "VehiDE annotations contain no clean class; false-positive rate is "
            "not measurable on this dataset."
        )
    if detection_failures:
        notes.append(
            f"{detection_failures} image(s) could not be assessed and were "
            "counted as not detected."
        )
    return VehideEvaluation(
        images=len(subset.images),
        damaged_found=damaged_hit,
        clean_flagged=clean_flagged,
        detection_rate=(
            round(damaged_hit / damaged_total, 4) if damaged_total else 0.0
        ),
        false_positive_rate=(
            round(clean_flagged / clean_total, 4) if clean_total else 0.0
        ),
        notes=notes,
    )
