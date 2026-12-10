"""Setup checks: the handoff fixture is valid and the image tools work on this machine."""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import jsonschema
import numpy as np
import resvg_py

from models import EvidenceStore

FIXTURE = Path(__file__).parent / "fixtures" / "syn_001_store.json"


def test_handoff_fixture_matches_schema_and_models(official_schema):
    data = json.loads(FIXTURE.read_text("utf-8"))
    jsonschema.validate(data, official_schema)
    EvidenceStore.model_validate(data)


def test_svg_renders_and_red_zone_is_visible(repo_root):
    svg = (repo_root / "data" / "sample-claim" / "damage-left-side.svg").read_text("utf-8")
    png = bytes(resvg_py.svg_to_bytes(svg_string=svg, skip_system_fonts=True))
    image = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    red = cv2.inRange(hsv, (0, 110, 80), (8, 255, 255))
    assert image.shape == (700, 1200, 3)
    assert red.any()
