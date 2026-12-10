import pytest

from vericlaim.bareme import boxes_to_keys, resolve
from vericlaim.docai import BackendUnavailable, assert_local, parse_json
from vericlaim.extractors import Extractors
from vericlaim.parts import compatible, parse_part


def test_remote_endpoint_refused():
    with pytest.raises(BackendUnavailable):
        assert_local("https://api.openai.com/v1")
    assert_local("http://127.0.0.1:8081/v1")


def test_parse_json_variants():
    assert parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json('<think>x</think>{"a": 2}') == {"a": 2}


def test_nuextract_output_normalized():
    e = Extractors(use_vlm=False)
    raw = {"type_document": "devis_reparation_automobile", "date_devis": "05/08/2026", "total_ttc": "7 100,00",
           "lignes": [{"designation": "Capot Moteur", "quantite": 1, "prix_unitaire": "1 200,00", "montant": 1200}]}
    x = e._from_nx_devis(__import__("pathlib").Path("d.png"), raw, {"latency_s": 1})
    assert x.get("date_devis") == "2026-08-05" and x.get("total_ttc") == 7100.0
    assert x.line_items[0]["prix_unitaire"] == 1200.0 and x.fields["vehicule_immatriculation"]["value"] is None


def test_constat_fallback_without_models(tmp_path):
    from PIL import Image
    p = tmp_path / "x.png"
    Image.new("RGB", (400, 300), "white").save(p)
    x = Extractors(use_vlm=False).constat(p)
    assert x.backend == "ocr-regex" and x.detected_type == "illisible" and x.get("date_accident") is None


@pytest.mark.parametrize("text,canon,zone,side", [
    ("Capot Moteur", "hood", "front", None), ("Parabole cote droite", "windshield", "front", "right"),
    ("Pare choc avant", "front_bumper", "front", None), ("Feu AR D", "taillight", "rear", "right"),
    ("Dressage Masque Avant", "front_panel", "front", None), ("Aile AVG", "front_fender", "front", "left"),
])
def test_parts_lexicon(text, canon, zone, side):
    p = parse_part(text)
    assert (p.canonical, p.zone, p.side) == (canon, zone, side)


def test_compatibility():
    assert compatible(parse_part("pare-choc avant"), parse_part("pare-chocs arriere")) == "zone_conflict"
    assert compatible(parse_part("porte avant gauche"), parse_part("porte arriere droite")) == "side_conflict"
    assert compatible(parse_part("aile avant"), parse_part("moteur")) == "unrelated"


@pytest.mark.parametrize("a,b,n,case,sa", [([1], [2], "MA23", 1, 100), ([8], [11], "MA23", 12, 0),
                                           ([14], [2], "MA23", 3, 100), ([5], [16], "MA23", 7, 0),
                                           ([8], [], "EU17", 1, 100), ([10], [], "EU17", 3, 100)])
def test_bareme_cases(a, b, n, case, sa):
    r = resolve(boxes_to_keys(a, n), boxes_to_keys(b, n))
    assert r.cid_case == case and r.share_A == sa


def test_bareme_conflict_goes_to_human():
    r = resolve(boxes_to_keys([1], "MA23"), boxes_to_keys([23], "MA23"))
    assert r.status == "conflict" and r.needs_human
