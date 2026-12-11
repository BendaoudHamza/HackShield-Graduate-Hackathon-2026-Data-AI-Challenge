"""Torch-free tests for the annotation parsing and metric helpers of scripts/train_vehide.py.

These cannot prove the training loop works (that needs torch + a GPU run: see the Colab smoke test),
but they pin down everything that is plain Python: VIA parsing, class building, splitting, thresholds.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("train_vehide", ROOT / "scripts" / "train_vehide.py")
tv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tv)


def poly(x0, y0, x1, y1):
    return {"name": "polygon", "all_points_x": [x0, x1, x1, x0], "all_points_y": [y0, y0, y1, y1]}


def entry(name, regions):
    return {"filename": name, "size": 1, "regions": {str(i): r for i, r in enumerate(regions)}}


def region(shape, **attrs):
    return {"shape_attributes": shape, "region_attributes": attrs}


def test_polygon_and_other_shapes_to_box():
    assert tv.shape_to_box(poly(10, 20, 50, 80)) == [10.0, 20.0, 50.0, 80.0]
    assert tv.shape_to_box({"name": "rect", "x": 5, "y": 6, "width": 10, "height": 20}) == [5.0, 6.0, 15.0, 26.0]
    assert tv.shape_to_box({"name": "circle", "cx": 10, "cy": 10, "r": 4}) == [6.0, 6.0, 14.0, 14.0]
    assert tv.shape_to_box({"name": "point"}) is None
    assert tv.shape_to_box({"name": "polygon", "all_points_x": [], "all_points_y": []}) is None
    assert tv.shape_to_box(None) is None


@pytest.mark.parametrize(
    "attrs, expected",
    [({"name": "dent"}, "dent"), ({"name": " dent "}, "dent"), ({"name": {"dent": True, "scratch": False}}, "dent"),
     ({"name": {"a": False}}, None), ({"name": ["x", "y"]}, "x"), ({"name": ""}, None), ({}, None)],
)
def test_region_label_variants(attrs, expected):
    assert tv.region_label({"region_attributes": attrs}, "name") == expected


def test_load_via_layouts(tmp_path):
    flat = {"a.jpg1": entry("a.jpg", []), "b.jpg2": entry("b.jpg", [])}
    wrapped = {"_via_img_metadata": flat, "_via_settings": {}}
    for i, data in enumerate((flat, wrapped, list(flat.values()))):
        p = tmp_path / f"{i}.json"
        p.write_text(json.dumps(data))
        assert [e["filename"] for e in tv.load_via_entries(p)] == ["a.jpg", "b.jpg"]
    bad = tmp_path / "bad.json"
    bad.write_text("3")
    assert tv.load_via_entries(bad) == []  # main() turns "no entries" into a clear SystemExit


def test_regions_may_be_a_list():
    e = {"filename": "x.jpg", "regions": [region(poly(0, 0, 10, 10), name="dent")]}
    assert len(tv.iter_regions(e)) == 1


def test_build_items_counts_everything_it_drops(tmp_path):
    index = {"a.jpg": "/data/a.jpg", "c.jpg": "/data/c.jpg"}
    entries = [
        entry("a.jpg", [region(poly(0, 0, 50, 50), name="dent"), region(poly(0, 0, 1, 1), name="dent"),
                        region({"name": "point"}, name="dent"), region(poly(0, 0, 9, 9), other="x"),
                        region(poly(0, 0, 40, 40), name="ok-part")]),
        entry("missing.jpg", [region(poly(0, 0, 50, 50), name="dent")]),
        entry("c.jpg", []),
    ]
    items, dropped = tv.build_raw_items(entries, index, "name", {"ok-part"})
    assert [i["filename"] for i in items] == ["a.jpg", "c.jpg"]
    assert items[0]["labels"] == ["dent"] and items[0]["boxes"] == [[0.0, 0.0, 50.0, 50.0]]
    assert items[1]["boxes"] == []  # an image with no region is kept as a negative
    assert dropped == {"region_degenerate_box": 1, "region_bad_shape": 1, "region_no_label": 1,
                       "region_ignored_label": 1, "image_missing_on_disk": 1}


def test_classes_ordered_by_frequency_then_name_and_min_count():
    items = [{"labels": ["b", "a", "a", "c"]}, {"labels": ["a", "b", "rare"]}]
    assert tv.build_classes(items) == ["a", "b", "c", "rare"]
    assert tv.build_classes(items, min_count=2) == ["a", "b"]


def test_encode_items_uses_ids_from_one_and_drops_unknown_labels():
    raw = [{"path": "p", "filename": "p", "boxes": [[0, 0, 5, 5], [1, 1, 6, 6]], "labels": ["a", "zzz"]}]
    enc, dropped = tv.encode_items(raw, ["a", "b"])
    assert enc[0]["labels"] == [1] and enc[0]["boxes"] == [[0, 0, 5, 5]] and dropped == 1


def test_pick_label_key(capsys):
    entries = [entry("a.jpg", [region(poly(0, 0, 9, 9), name="dent", extra="x")])]
    with pytest.raises(SystemExit):
        tv.pick_label_key(entries, None)  # two keys: must be chosen explicitly
    with pytest.raises(SystemExit):
        tv.pick_label_key(entries, "nope")
    assert tv.pick_label_key(entries, "name") == "name"
    assert tv.pick_label_key([entry("a.jpg", [region(poly(0, 0, 9, 9), name="dent")])], None) == "name"


def test_inspect_summary():
    entries = [entry("a.jpg", [region(poly(0, 0, 9, 9), name="dent"), region(poly(0, 0, 9, 9), name="dent")]),
               entry("b.jpg", [])]
    s = tv.inspect_annotations(entries, {"a.jpg": "/x/a.jpg"})
    assert s["images_in_json"] == 2 and s["images_with_regions"] == 1 and s["images_without_regions"] == 1
    assert s["images_missing_on_disk"] == 1 and s["regions_total"] == 2 and s["shape_types"] == {"polygon": 2}
    assert s["values_by_key"] == {"name": {"dent": 2}}


def test_split_by_image_is_deterministic_disjoint_and_complete():
    items = [{"filename": f"{i}.jpg"} for i in range(50)]
    a1, d1 = tv.split_by_image(items, 0.1, seed=7)
    a2, d2 = tv.split_by_image(list(reversed(items)), 0.1, seed=7)  # input order must not matter
    assert [i["filename"] for i in d1] == [i["filename"] for i in d2]
    assert len(d1) == 5 and len(a1) == 45
    assert {i["filename"] for i in a1}.isdisjoint({i["filename"] for i in d1})
    assert {i["filename"] for i in tv.split_by_image(items, 0.1, seed=8)[1]} != {i["filename"] for i in d1}


def test_index_images(tmp_path):
    (tmp_path / "image").mkdir()
    (tmp_path / "image" / "a.JPG").write_bytes(b"x")
    (tmp_path / "image" / "notes.txt").write_bytes(b"x")
    assert list(tv.index_images(tmp_path)) == ["a.JPG"]


def test_box_iou():
    assert tv.box_iou([0, 0, 10, 10], [0, 0, 10, 10]) == 1.0
    assert tv.box_iou([0, 0, 10, 10], [20, 20, 30, 30]) == 0.0
    assert tv.box_iou([0, 0, 10, 10], [5, 0, 15, 10]) == pytest.approx(50 / 150)


def _pred(boxes, scores, labels):
    return {"boxes": boxes, "scores": scores, "labels": labels}


def _gt(boxes, labels):
    return {"boxes": boxes, "labels": labels}


def test_box_prf_counts_tp_fp_fn_and_respects_class_and_threshold():
    preds = [_pred([[0, 0, 10, 10], [50, 50, 60, 60], [0, 0, 10, 10]], [0.9, 0.8, 0.3], [1, 1, 2])]
    gts = [_gt([[0, 0, 10, 10], [100, 100, 120, 120]], [1, 1])]
    r = tv.box_prf(preds, gts, 0.5)
    assert (r["tp"], r["fp"], r["fn"]) == (1, 1, 1)
    assert r["precision"] == 0.5 and r["recall"] == 0.5 and r["f1"] == 0.5
    # lowering the threshold admits the wrong-class box (a false positive, never a match)
    assert tv.box_prf(preds, gts, 0.2)["fp"] == 2
    # a duplicate detection of one object is one tp and one fp
    dup = [_pred([[0, 0, 10, 10], [0, 0, 10, 10]], [0.9, 0.8], [1, 1])]
    assert tv.box_prf(dup, [_gt([[0, 0, 10, 10]], [1])], 0.5)["fp"] == 1


def test_choose_threshold_picks_best_f1_and_is_reported_in_the_table():
    preds = [_pred([[0, 0, 10, 10], [50, 50, 60, 60]], [0.9, 0.3], [1, 1])]  # the 0.3 box is a false positive
    gts = [_gt([[0, 0, 10, 10]], [1])]
    thr, table = tv.choose_threshold(preds, gts)
    assert thr > 0.3 and len(table) == len(tv.THRESHOLD_GRID)
    assert next(r for r in table if r["threshold"] == thr)["f1"] == 1.0


def test_image_level_metrics_and_the_no_negatives_note():
    preds = [_pred([[0, 0, 5, 5]], [0.9], [1]), _pred([], [], []), _pred([[0, 0, 5, 5]], [0.2], [1])]
    gts = [_gt([[0, 0, 5, 5]], [1]), _gt([[0, 0, 5, 5]], [1]), _gt([], [])]
    r = tv.image_level(preds, gts, 0.5)
    assert (r["tp"], r["fn"], r["fp"], r["tn"]) == (1, 1, 0, 1) and r["recall"] == 0.5 and r["note"] == ""
    only_pos = tv.image_level(preds[:2], gts[:2], 0.5)
    assert only_pos["negatives"] == 0 and "trivially" in only_pos["note"]


def test_script_help_runs_without_torch():
    import subprocess
    import sys

    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "train_vehide.py"), "--help"],
                         capture_output=True, text=True, check=True).stdout
    assert "--inspect" in out and "--label-key" in out and "--resume" in out


def test_inspect_mode_end_to_end_without_torch(tmp_path):
    """Run the real CLI on a miniature VIA dataset: --inspect must work on any machine."""
    import subprocess
    import sys

    (tmp_path / "image").mkdir()
    for n in ("a.jpg", "b.jpg"):
        (tmp_path / "image" / n).write_bytes(b"not really an image")
    ann = {"a.jpg1": entry("a.jpg", [region(poly(0, 0, 30, 30), name="dent")]), "b.jpg2": entry("b.jpg", [])}
    (tmp_path / tv.DEFAULT_TRAIN_JSON).write_text(json.dumps(ann))
    (tmp_path / tv.DEFAULT_VAL_JSON).write_text(json.dumps(ann))
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "train_vehide.py"), "--root", str(tmp_path), "--inspect"],
                         capture_output=True, text=True, check=True).stdout
    assert "region_attributes keys: {'name': 1}" in out and "'dent': 1" in out and "images_without_regions: 1" in out


# ---- regression: the real VehiDE file parsed to 0 entries with the first loader ------------------


def _dump(tmp_path, data, name="a.json"):
    p = tmp_path / name
    p.write_text(json.dumps(data))
    return p


R = [region(poly(0, 0, 9, 9), name="dent")]


@pytest.mark.parametrize(
    "data",
    [
        # name field called "name" instead of "filename"
        {"x.jpg": {"name": "x.jpg", "regions": R}, "y.png": {"name": "y.png", "regions": []}},
        # no name field at all: the dict key is the file name
        {"x.jpg": {"regions": R}, "y.png": {"regions": []}},
        # VIA key = file name + size in bytes
        {"x.jpg12345": {"regions": R}, "y.png999": {"regions": []}},
        # wrapped under an arbitrary key, with unrelated sibling settings
        {"_via_settings": {"project": {"name": "VehiDE"}}, "annotations": {"x.jpg": {"regions": R}, "y.png": {"regions": []}}},
        # a list of entries using "file_name"
        [{"file_name": "x.jpg", "regions": R}, {"file_name": "y.png", "regions": []}],
    ],
    ids=["name-field", "key-is-filename", "key-with-size", "wrapped", "list-file_name"],
)
def test_loader_accepts_the_common_layouts(tmp_path, data):
    entries = tv.load_via_entries(_dump(tmp_path, data))
    assert [e["filename"] for e in entries] == ["x.jpg", "y.png"]
    assert len(tv.iter_regions(entries[0])) == 1


def test_loader_ignores_settings_blocks_that_have_a_name_field(tmp_path):
    data = {"_via_settings": {"project": {"name": "not-an-image"}}, "_via_img_metadata": {"x.jpg1": {"filename": "x.jpg", "regions": R}}}
    assert [e["filename"] for e in tv.load_via_entries(_dump(tmp_path, data))] == ["x.jpg"]


def test_unknown_layout_gives_no_entries_and_describe_structure_shows_why(tmp_path):
    p = _dump(tmp_path, {"info": {"year": 2024}, "images": [{"id": 1, "path": "weird"}]})
    assert tv.load_via_entries(p) == []
    text = "\n".join(tv.describe_structure(p))
    assert "top level: dict" in text and "first keys" in text and "first value" in text


def test_inspect_prints_the_raw_structure_and_flags_an_unparsed_file(tmp_path):
    import subprocess
    import sys

    (tmp_path / "image").mkdir()
    (tmp_path / "image" / "a.jpg").write_bytes(b"x")
    bad = {"info": {"year": 2024}, "images": [{"id": 1, "path": "weird"}]}
    (tmp_path / tv.DEFAULT_TRAIN_JSON).write_text(json.dumps(bad))
    (tmp_path / tv.DEFAULT_VAL_JSON).write_text(json.dumps(bad))
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "train_vehide.py"), "--root", str(tmp_path), "--inspect"],
                         capture_output=True, text=True, check=True).stdout
    assert "file structure" in out and "first keys" in out and "No image entries could be parsed" in out


# ---- regression: the real VehiDE regions are flat {"all_x", "all_y", "class"} --------------------


def flat(x0, y0, x1, y1, cls):
    return {"all_x": [x0, x1, x1, x0], "all_y": [y0, y0, y1, y1], "class": cls}


def test_flat_vehide_region_box_and_label():
    r = flat(10, 20, 50, 80, "rach")
    assert tv.region_to_box(r) == [10.0, 20.0, 50.0, 80.0]
    assert tv.region_label(r, "class") == "rach"
    assert tv.region_label(r, "all_x") is None  # structural fields are never labels
    assert tv.region_attribute_names(r) == ["class"]
    assert tv.region_shape_name(r) == "flat-polygon(all_x/all_y)"
    assert tv.region_to_box({"class": "x"}) is None


def test_via_regions_still_work_through_the_same_helpers():
    r = region(poly(0, 0, 10, 10), name="dent")
    assert tv.region_to_box(r) == [0.0, 0.0, 10.0, 10.0] and tv.region_label(r, "name") == "dent"
    assert tv.region_shape_name(r) == "polygon"


def test_flat_dataset_end_to_end_label_key_is_found_and_items_built():
    entries = [{"filename": "a.jpg", "name": "a.jpg",
                "regions": [flat(0, 0, 50, 50, "rach"), flat(5, 5, 60, 60, "mat_bo_phan"), flat(0, 0, 1, 1, "rach")]}]
    assert tv.pick_label_key(entries, None) == "class"  # the only candidate key: used and announced
    items, dropped = tv.build_raw_items(entries, {"a.jpg": "/x/a.jpg"}, "class", set())
    assert items[0]["labels"] == ["rach", "mat_bo_phan"] and dropped == {"region_degenerate_box": 1}
    assert tv.build_classes(items) == ["mat_bo_phan", "rach"]
    summary = tv.inspect_annotations(entries, {"a.jpg": "/x/a.jpg"})
    assert summary["shape_types"] == {"flat-polygon(all_x/all_y)": 3}
    assert summary["region_attribute_keys"] == {"class": 3}
    assert summary["values_by_key"] == {"class": {"rach": 2, "mat_bo_phan": 1}}


def test_inspect_cli_reports_coordinates_outside_the_image(tmp_path):
    import subprocess
    import sys

    from PIL import Image

    (tmp_path / "image").mkdir()
    Image.new("RGB", (100, 80)).save(tmp_path / "image" / "a.jpg")
    ann = {"a.jpg": {"name": "a.jpg", "regions": [flat(0, 0, 50, 50, "rach"), flat(0, 0, 400, 300, "rach")]}}
    for name in (tv.DEFAULT_TRAIN_JSON, tv.DEFAULT_VAL_JSON):
        (tmp_path / name).write_text(json.dumps(ann))
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "train_vehide.py"), "--root", str(tmp_path), "--inspect"],
                         capture_output=True, text=True, check=True).stdout
    assert "coordinate check: 1 of 2 boxes fall outside their image" in out and "do NOT train yet" in out
    assert "region_attributes keys: {'class': 2}" in out