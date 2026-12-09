"""Tests du nettoyage VehiDE -> YOLO (sans le vrai dataset : images generees)."""
import json
from collections import Counter

from PIL import Image

from vericlaim.vision.convert_vehide import clean_polygon, convert


def test_clip_negative_coordinates():
    r = Counter()
    pts = clean_polygon([-4, 50, 50, -4], [-2, -2, 40, 40], 100, 80, r)
    assert pts and min(x for x, _ in pts) >= 0 and min(y for _, y in pts) >= 0
    assert r["corrige_coordonnees_hors_image"] == 1


def test_self_intersecting_polygon_is_repaired():
    r = Counter()
    pts = clean_polygon([0, 60, 0, 60], [0, 60, 60, 0], 100, 100, r)  # "noeud papillon"
    assert pts is not None and r["corrige_polygone_invalide"] == 1


def test_degenerate_polygons_are_removed():
    r = Counter()
    assert clean_polygon([1, 2], [1, 2], 100, 100, r) is None
    assert clean_polygon([1, 1, 1], [1, 2, 3], 100, 100, r) is None
    assert r["retire_moins_de_3_points"] == 1 and r["retire_surface_nulle"] == 1


def _make_vehide(root, n_val=10):
    (root / "image" / "image").mkdir(parents=True)
    (root / "validation" / "validation").mkdir(parents=True)
    region = {"all_x": [10, 90, 90, 10], "all_y": [10, 10, 50, 50], "class": "mop_lom"}
    train = {"t1.jpg": {"name": "t1.jpg", "regions": [region, {**region, "class": "inconnue"}]}}
    val = {f"v{i}.jpg": {"name": f"v{i}.jpg", "regions": [region]} for i in range(n_val)}
    for d, sub in ((train, "image/image"), (val, "validation/validation")):
        for name in d:
            Image.new("RGB", (100, 60)).save(root / sub / name)
    (root / "0Train_via_annos.json").write_text(json.dumps(train))
    (root / "0Val_via_annos.json").write_text(json.dumps(val))


def test_convert_end_to_end(tmp_path):
    src, out = tmp_path / "vehide", tmp_path / "yolo"
    _make_vehide(src)
    s = convert(src, out, test_fraction=0.5, mode="copy")
    assert s["images"] == {"train": 1, "val": 5, "test": 5}
    assert s["corrections"]["retire_classe_inconnue"] == 1
    line = (out / "labels" / "train" / "t1.txt").read_text().split()
    assert line[0] == "1" and all(0 <= float(v) <= 1 for v in line[1:])
    assert (out / "images" / "test").is_dir() and "nc: 7" in (out / "data.yaml").read_text()
    # val et test disjoints
    val = {p.name for p in (out / "labels" / "val").iterdir()}
    test = {p.name for p in (out / "labels" / "test").iterdir()}
    assert not val & test
