"""Regression tests for the Streamlit review portal.

The portal is optional (``[demo]`` extra); these tests are skipped when
Streamlit is not installed.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("streamlit")

from streamlit.testing.v1 import AppTest  # noqa: E402

APP = Path(__file__).resolve().parents[1] / "demo" / "app.py"


def _subheaders(at: AppTest) -> list[str]:
    return [str(item.value) for item in at.subheader]


def test_perturbation_is_applied_and_decision_survives_rerun() -> None:
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    assert not at.exception

    at.radio[0].set_value("CLM-SYN-001").run()
    perturbation = next(
        box
        for box in at.selectbox
        if box.label.startswith("Perturbation appliquee")
    )
    perturbation.set_value("missing_estimate").run()
    analyse = next(btn for btn in at.button if btn.label == "Analyser le dossier")
    analyse.click().run()

    assert not at.exception
    assert any("human_review" in text for text in _subheaders(at))

    # A plain rerun (any widget interaction) must keep the decision visible.
    at.radio[0].set_value("CLM-SYN-001").run()
    assert any("human_review" in text for text in _subheaders(at))
