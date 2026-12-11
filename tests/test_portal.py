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

    claim_radio = next(
        radio for radio in at.radio if radio.label == "Dossier a analyser"
    )
    claim_radio.set_value("CLM-SYN-001").run()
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
    claim_radio = next(
        radio for radio in at.radio if radio.label == "Dossier a analyser"
    )
    claim_radio.set_value("CLM-SYN-001").run()
    assert any("human_review" in text for text in _subheaders(at))


def _sample_zip(sample_claim_dir: Path) -> bytes:
    import io
    import zipfile

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for path in sample_claim_dir.iterdir():
            if path.is_file():
                archive.write(path, f"demo/{path.name}")
    return buffer.getvalue()


def test_upload_mode_runs_and_exposes_downloads(
    monkeypatch, tmp_path, sample_claim_dir
) -> None:
    monkeypatch.setenv("VAR_DIR", str(tmp_path / "var"))
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    assert not at.exception

    mode = next(radio for radio in at.radio if radio.label == "Mode")
    mode.set_value("Déposer un dossier").run()
    assert not at.exception

    at.file_uploader[0].set_value(
        ("sample.zip", _sample_zip(sample_claim_dir), "application/zip")
    ).run()
    analyse = next(btn for btn in at.button if btn.label == "Analyser le dépôt")
    analyse.click().run()

    assert not at.exception
    assert any("covered" in text for text in _subheaders(at))
    labels = [button.label for button in at.download_button]
    assert "Décision JSON" in labels
    assert "Dossier complet" in labels
