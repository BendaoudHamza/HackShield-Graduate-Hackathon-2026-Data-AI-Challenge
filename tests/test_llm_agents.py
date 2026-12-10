"""Agents LLM testes avec de faux modeles (aucun appel reseau)."""
import json

import pytest
from PIL import Image

from vericlaim.agents.document_agent import read_estimate
from vericlaim.agents.image_agent import parse_photo
from vericlaim.images import to_jpeg
from vericlaim.interfaces import ExtractionError

LIBRE = "Garage Atlas. Total a payer : 1 850,50 euros TTC, etabli le 18/11/2026."
PHOTO = {"exploitable": True, "dommage_visible": True, "avant_arriere": "avant", "cote": "gauche",
         "gravite": "moyenne", "confiance": 0.9}


def _llm(**values):
    return lambda prompt: json.dumps(values)


def test_devis_libre_lu_et_verifie():
    ev = {e.evidence_id: e for e in read_estimate(
        LIBRE, "d.txt", _llm(montant_total_ttc="1 850,50 euros", date_devis="18/11/2026"))}
    assert ev["ev-pdf-estimate-amount"].attributes["amount_eur"] == 1850.5
    assert ev["ev-pdf-estimate-date"].attributes["estimate_date"] == "2026-11-18"


def test_montant_invente_par_le_llm_rejete():
    with pytest.raises(ExtractionError):
        read_estimate(LIBRE, "d.txt", _llm(montant_total_ttc="9999"))


@pytest.fixture
def photo(tmp_path):
    p = tmp_path / "choc.jpg"
    Image.new("RGB", (40, 30), "red").save(p)
    return p


def test_photo_valide(photo):
    ev = parse_photo(photo, lambda prompt, url: json.dumps(PHOTO))
    assert ev.attributes["zone"] == "avant gauche" and ev.confidence == 0.8


@pytest.mark.parametrize("change", [{"exploitable": False}, {"confiance": 0.2}, {"cote": "dessus"},
                                    {"dommage_visible": "oui"}])
def test_reponse_vision_douteuse_rejetee(photo, change):
    with pytest.raises(ExtractionError):
        parse_photo(photo, lambda prompt, url: json.dumps({**PHOTO, **change}))


def test_photo_sans_cle(photo):
    with pytest.raises(ExtractionError):
        parse_photo(photo, None)


@pytest.mark.parametrize("suffix", [".png", ".webp", ".bmp", ".gif", ".tiff"])
def test_formats_convertis_en_jpeg(tmp_path, suffix):
    p = tmp_path / f"a{suffix}"
    Image.new("RGB", (3000, 2000), "blue").save(p)
    assert to_jpeg(p)[:2] == b"\xff\xd8"


def test_svg_rendu_sans_ses_textes(tmp_path):
    base = '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100">{}</svg>'
    avec, sans = tmp_path / "a.svg", tmp_path / "b.svg"
    avec.write_text(base.format('<rect width="50" height="50"/><text x="60" y="50">aucun dommage</text>'))
    sans.write_text(base.format('<rect width="50" height="50"/>'))
    assert to_jpeg(avec) == to_jpeg(sans)


def test_fichier_qui_n_est_pas_une_image(tmp_path):
    p = tmp_path / "x.jpg"
    p.write_text("pas une image")
    with pytest.raises(ExtractionError):
        parse_photo(p, lambda prompt, url: json.dumps(PHOTO))
