"""Les deux demonstrations doivent toujours tourner (CLI sans dependance, Streamlit optionnel)."""

import pytest

from tests.conftest import ROOT


def test_cli_demo_runs(capsys):
    from vericlaim.demo import main

    assert main() == 0
    out = capsys.readouterr().out
    assert "citation_invalid" in out          # le validateur rejette la citation inventee
    assert "identique : True" in out          # arbitre aveugle
    assert "statut : degraded" in out         # cas degrade observable


def test_streamlit_app_smoke():
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(ROOT / "app" / "streamlit_app.py"), default_timeout=60)
    at.run()
    at.sidebar.radio[0].set_value("Cas officiels").run()
    at.sidebar.selectbox[0].set_value("CLM-SYN-003").run()
    at.sidebar.button[0].click().run()
    assert not at.exception
    page = " ".join(m.value for m in at.markdown)
    assert "Revue fraude" in page
    assert "0.77" in page
    assert "Conforme a l'attendu" in page
    # le resultat survit a une reexecution (changement d'onglet, telechargement...)
    at.run()
    assert "Revue fraude" in " ".join(m.value for m in at.markdown)
