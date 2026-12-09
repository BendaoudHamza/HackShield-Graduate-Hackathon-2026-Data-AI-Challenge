"""The demo UI must render without exception for every case and under perturbation."""
from pathlib import Path

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

APP = str(Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py")


@pytest.mark.parametrize("idx", [0, 1, 2, 3])
def test_ui_renders_each_case(idx):
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.selectbox[0].select_index(idx).run()
    assert not at.exception
    assert len(at.tabs) == 6


def test_ui_perturbation_drop_attachments():
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.checkbox[0].check().run()
    assert not at.exception
    assert any("REVUE HUMAINE" in m.value for m in at.markdown)
