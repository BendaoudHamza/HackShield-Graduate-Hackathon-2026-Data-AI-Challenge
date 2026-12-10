"""Unit tests of api/demo.py: the demo catalog, degraded copies, the blind-arbiter proof and the
photo drawing the web app relies on (moved from the former Streamlit test file; same checks)."""

import hashlib
import io
from pathlib import Path
from typing import Any

import pytest

from api import demo

REPO_ROOT = Path(__file__).resolve().parents[1]
CLAIM_DATA = [REPO_ROOT / "data" / d for d in ("sample-claim", "synthetic-dataset", "hidden-eval-v2")]


def _tree(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def _run(key: str, options: tuple[str, ...] = ()) -> dict[str, Any]:
    return demo.run_demo_claim(demo.get_claim(key), options)


def test_catalog_has_dev_photo_and_hidden_claims() -> None:
    keys = [c.key for c in demo.catalog()]
    assert keys[:5] == ["CLM-DEMO-001", "CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"]
    assert {"PHO-001", "PHO-002", "PHO-003"} <= set(keys)
    assert sum(k.startswith("HV2-") for k in keys) >= 3


def test_photo_missing_claim_runs_without_vision() -> None:
    res = _run("PHO-003")
    assert res["decision"]["route"] == "human_review"
    assert "invalid_input" in res["decision"]["error_states"]
    assert "C-03" in res["decision"]["citations"]


@pytest.mark.parametrize(
    ("option", "route", "rule"),
    [
        ("drop_attachment", "human_review", "R4_missing_evidence"),
        ("shift_date", "automatic", "R3_outside_period"),
        ("corrupt_estimate", "human_review", "R1_blocking_error"),
        ("inflate_amount", "fraud_review", "R5_fraud_review"),
    ],
)
def test_each_degradation_runs_on_a_copy(option: str, route: str, rule: str) -> None:
    before = [_tree(d) for d in CLAIM_DATA]
    res = _run("CLM-SYN-001", (option,))
    assert res["decision"]["route"] == route
    assert res["decision"]["rule_fired"] == rule
    assert res["degradations"] and res["schema_valid"]
    assert res["expected"] is None  # labels do not apply to a degraded copy
    assert [_tree(d) for d in CLAIM_DATA] == before


@pytest.mark.parametrize("key", ["CLM-DEMO-001", "CLM-SYN-003", "CLM-SYN-004"])
def test_blind_arbiter_proof_is_identical_without_file_access(key: str) -> None:
    res = _run(key)
    proof = demo.blind_arbiter_proof(res["store"], res["decision"])
    assert proof["identical"], proof["diff"] or proof["error"]
    assert proof["file_access_attempts"] == []
    assert proof["folder_contents"] == ["evidence-store.json"]


def test_file_guard_blocks_and_restores_open(tmp_path: Path) -> None:
    target = tmp_path / "x.txt"
    target.write_text("raw", encoding="utf-8")
    with demo.no_file_access() as attempts, pytest.raises(PermissionError):
        target.read_text(encoding="utf-8")
    assert attempts and target.read_text(encoding="utf-8") == "raw"


def test_draw_detections_hook_returns_png() -> None:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (120, 80), "white").save(buf, format="PNG")
    box = {"bbox": [10, 10, 60, 50], "label": "dent", "confidence": 0.8}
    out = demo.draw_detections(buf.getvalue(), [box])
    img = Image.open(io.BytesIO(out))
    assert img.size == (120, 80)
    assert img.getpixel((10, 30)) != (255, 255, 255)  # box edge drawn
    assert img.getpixel((100, 70)) == (255, 255, 255)


def test_displayed_photo_has_the_plate_stamp_blurred() -> None:
    """demo.draw_detections is the app's only way to show a photo; its output is blurred top-left."""
    import numpy as np
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (800, 600), (128, 128, 128))
    draw = ImageDraw.Draw(img)
    for x in range(0, 240, 4):  # "BKS: ..." text stand-in
        draw.line([(x, 0), (x, 48)], fill="white", width=2)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=95)

    def detail(im: Image.Image) -> float:
        return float(np.abs(np.diff(np.asarray(im.convert("L").crop((0, 0, 240, 48)), float), axis=1)).mean())

    shown = Image.open(io.BytesIO(demo.draw_detections(buf.getvalue(), [])))
    assert detail(shown) < 0.1 * detail(img)
