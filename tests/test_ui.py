"""Smoke tests for the Streamlit UI: every precomputed case and the dashboard render without an exception."""

import json

import pytest

from tests.conftest import ROOT

st_testing = pytest.importorskip("streamlit.testing.v1")
INDEX = ROOT / "results" / "demo" / "index.json"
CASES = json.loads(INDEX.read_text(encoding="utf-8")) if INDEX.is_file() else []


def _page(name):
    return st_testing.AppTest.from_file(str(ROOT / "ui" / name), default_timeout=60)


@pytest.mark.parametrize("row", CASES, ids=[r["claim_id"] for r in CASES])
def test_review_page_renders_every_case(row):
    at = _page("review.py")
    at.session_state["group"] = "Kit cases" if row["group"] == "kit" else "Demo scenarios"  # segmented control
    at.run()
    assert not at.exception
    label = next(o for o in at.sidebar.selectbox[0].options if o.startswith(row["claim_id"]))
    at.sidebar.selectbox[0].set_value(label).run()
    assert not at.exception, at.exception
    assert row["claim_id"] in at.title[0].value


def test_svg_annotation_is_visible_in_the_review_page():
    at = _page("review.py").run()  # default: CLM-SYN-001, whose photo is an SVG
    badges = [m.value for m in at.markdown] + [str(b.proto) for b in at.get("badge")]
    assert any("not computer vision" in b for b in badges)


def test_dashboard_renders():
    at = _page("dashboard.py").run()
    assert not at.exception, at.exception


def test_index_covers_the_kit_and_scenarios():
    assert {r["claim_id"] for r in CASES} >= {"CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"}
    assert all(r["citations_valid"] for r in CASES)
