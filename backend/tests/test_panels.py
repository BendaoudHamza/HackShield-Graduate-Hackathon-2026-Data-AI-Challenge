"""Which panel a damage box is on: the overlap rule on small masks, and the real panel model's missing weights."""

from __future__ import annotations

import numpy as np
import pytest
from PIL import Image

from vericlaim.agents.panels import PanelHit, YoloPanelLocator, panel_under


def outlines(*rects: tuple[int, int, int, int]) -> np.ndarray:
    """One 100 x 100 mask per rectangle (x1, y1, x2, y2)."""
    masks = np.zeros((len(rects), 100, 100), dtype=bool)
    for mask, (x1, y1, x2, y2) in zip(masks, rects, strict=True):
        mask[y1:y2, x1:x2] = True
    return masks


def test_the_panel_covering_most_of_the_box_wins():
    """The box (0, 0)-(40, 10) has 30 columns on the bumper and 10 on the headlight."""
    masks = outlines((0, 0, 30, 100), (30, 0, 100, 100))
    hit = panel_under((0.0, 0.0, 40.0, 10.0), masks, ["front-bumper", "right_headlight"], [0.81, 0.95])
    assert hit == PanelHit(panel="front-bumper", side=None, share=0.75, score=0.81)


def test_a_paired_panel_gets_its_side():
    masks = outlines((0, 0, 30, 100), (30, 0, 100, 100))
    hit = panel_under((50.0, 0.0, 90.0, 10.0), masks, ["front-bumper", "right_headlight"], [0.81, 0.95])
    assert (hit.panel, hit.side, hit.share) == ("headlight", "right", 1.0)


def test_a_box_on_no_panel_gives_none():
    masks = outlines((0, 0, 10, 10))
    assert panel_under((50.0, 50.0, 90.0, 90.0), masks, ["hood"], [0.9]) is None


def test_missing_weights_raise_a_clear_error(tmp_path):
    with pytest.raises(FileNotFoundError, match="panel model weights not found"):
        YoloPanelLocator(tmp_path / "nope.pt").locate(Image.new("RGB", (64, 64)), [(0.0, 0.0, 10.0, 10.0)])
