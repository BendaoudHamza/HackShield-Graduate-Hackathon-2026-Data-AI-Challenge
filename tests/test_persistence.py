"""Tests for local persistence and detector caching."""

from pathlib import Path

from PIL import Image

from vericlaim.agents.image_agent_photo import (
    Detection,
    cache_key_for,
    process_photo,
)
from vericlaim.agents.image_agent_svg import BBox
from vericlaim.contracts.claim import Attachment, AttachmentKind
from vericlaim.persistence import ImageCache


def _image(path: Path, color: tuple[int, int, int] = (180, 180, 180)) -> Path:
    Image.new("RGB", (320, 240), color=color).save(path)
    return path


def _attachment(path: Path) -> Attachment:
    return Attachment(
        path=path,
        relative_path=path.name,
        kind=AttachmentKind.IMAGE,
        exists=True,
        size_bytes=path.stat().st_size,
    )


def _detections() -> list[Detection]:
    return [
        Detection(
            label="dent",
            confidence=0.72,
            bbox=BBox(x=10, y=10, width=80, height=60),
        )
    ]


def test_cache_roundtrip(tmp_path):
    with ImageCache(tmp_path / "cache.db") as cache:
        assert cache.get("missing") is None
        cache.put("key", _detections())
        assert cache.get("key") == _detections()


def test_cache_persists_across_reopen(tmp_path):
    path = tmp_path / "cache.db"
    with ImageCache(path) as cache:
        cache.put("key", _detections())

    with ImageCache(path) as reopened:
        stored = reopened.get("key")

    assert stored is not None
    assert stored[0].label == "dent"


def test_process_photo_uses_cache(tmp_path):
    image_path = _image(tmp_path / "photo.png")
    calls: list[Path] = []

    def detector(path: Path) -> list[Detection]:
        calls.append(path)
        return _detections()

    with ImageCache(tmp_path / "cache.db") as cache:
        first = process_photo(_attachment(image_path), set(), cache=cache, detector=detector)
        second = process_photo(_attachment(image_path), set(), cache=cache, detector=detector)

    assert first.cached is False
    assert second.cached is True
    assert len(calls) == 1
    assert second.findings[0].zone == first.findings[0].zone


def test_cache_key_changes_when_content_changes(tmp_path):
    image_path = _image(tmp_path / "photo.png")
    original_key = cache_key_for(image_path)
    _image(image_path, color=(10, 10, 10))

    assert cache_key_for(image_path) != original_key
