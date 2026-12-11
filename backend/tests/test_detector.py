"""The real damage model (models/damage_best.pt). Skipped when the weights or Ultralytics are not installed."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
from PIL import Image

from vericlaim.agents.detector import DAMAGE_TYPES, YoloDamageDetector
from vericlaim.config import get_settings

WEIGHTS = get_settings().damage_model_path
pytestmark = pytest.mark.skipif(not WEIGHTS.is_file() or importlib.util.find_spec("ultralytics") is None,
                                reason="damage model weights or ultralytics not installed")


@pytest.fixture(scope="module")
def detector() -> YoloDamageDetector:
    return YoloDamageDetector(WEIGHTS)


def test_model_knows_the_six_damage_types(detector):
    assert tuple(detector._load().names.values()) == DAMAGE_TYPES


def test_undamaged_bus_shows_no_confirmed_damage(detector):
    """Ultralytics' sample photo of a bus: no box at 0.5 or above, and every box respects the minimum score."""
    import ultralytics

    bus = Path(ultralytics.__file__).parent / "assets" / "bus.jpg"
    detections = detector.detect(Image.open(bus).convert("RGB"), min_score=0.25)
    assert all(0.25 <= d.score < 0.5 for d in detections)


def test_missing_weights_raise_a_clear_error(tmp_path):
    with pytest.raises(FileNotFoundError, match="weights not found"):
        YoloDamageDetector(tmp_path / "nope.pt").detect(Image.new("RGB", (64, 64)), min_score=0.25)
