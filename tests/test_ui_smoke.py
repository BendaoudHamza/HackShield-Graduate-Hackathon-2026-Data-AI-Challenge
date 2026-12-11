"""Smoke test of the optional Streamlit page (skipped when streamlit is not installed)."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("streamlit")
pytest.importorskip("pandas")
from streamlit.testing.v1 import AppTest  # noqa: E402

APP = str(Path(__file__).resolve().parents[1] / "ui" / "streamlit_app.py")


def _select(at: AppTest, label: str):
    return next(s for s in at.selectbox if s.label.startswith(label))


def test_page_loads_and_shows_the_first_reference_claim():
    at = AppTest.from_file(APP, default_timeout=120).run()
    assert not at.exception
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Decision"] and metrics["Route"]


def test_every_reference_claim_and_degradation_renders():
    at = AppTest.from_file(APP, default_timeout=120).run()
    for claim_id in list(_select(at, "Claim").options):
        _select(at, "Claim").set_value(claim_id).run()
        assert not at.exception, claim_id
        for degradation in list(_select(at, "Degrade").options):
            _select(at, "Degrade").set_value(degradation).run()
            assert not at.exception, (claim_id, degradation)
        _select(at, "Degrade").set_value("None").run()


def test_a_degraded_covered_claim_is_never_approved_automatically():
    at = AppTest.from_file(APP, default_timeout=120).run()
    _select(at, "Claim").set_value("CLM-SYN-001").run()
    _select(at, "Degrade").set_value("Delete the repair estimate").run()
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Route"] != "automatic" and metrics["Decision"] != "covered"