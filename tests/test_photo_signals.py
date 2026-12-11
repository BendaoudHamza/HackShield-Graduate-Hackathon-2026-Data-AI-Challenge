"""Fraud signals on raster photos (D-20): EXIF capture date vs incident date, and the same photo reused across
claims (perceptual hash). The date signal cites the photo's evidence, the reuse signal its pHash evidence; SVG kit
cases are not affected."""

import copy
import json
import shutil
from pathlib import Path

import pytest

from tests.conftest import KIT, kit_claims
from vericlaim.orchestrator import RunConfig, run_batch

pytest.importorskip("imagehash")


def _photo(path: Path, seed: int, capture: str | None = None, size=(640, 480)) -> Path:
    import numpy as np
    from PIL import Image, ImageDraw

    rng = np.random.default_rng(seed)
    im = Image.new("RGB", (640, 480), tuple(int(v) for v in rng.integers(150, 255, 3)))
    draw = ImageDraw.Draw(im)
    for _ in range(25):
        x0, y0 = int(rng.integers(0, 560)), int(rng.integers(0, 400))
        draw.rectangle([x0, y0, x0 + int(rng.integers(20, 120)), y0 + int(rng.integers(20, 120))],
                       fill=tuple(int(v) for v in rng.integers(0, 255, 3)))
    if size != (640, 480):
        im = im.resize(size)
    exif = Image.Exif()
    if capture:
        exif[306] = capture  # DateTime
        exif.get_ifd(0x8769)[36867] = capture  # DateTimeOriginal
    im.save(path, format="JPEG", quality=90, exif=exif)
    return path


def _run(tmp_path: Path, claims: list[tuple[str, list[Path]]], history=True):
    """Each entry: (new claim_id, extra photos) built from CLM-SYN-001 with its kit attachments."""
    files = tmp_path / "files"
    files.mkdir(exist_ok=True)
    base = next(c for c in kit_claims() if c["claim_id"] == "CLM-SYN-001")
    for p in base["attachments"]:
        shutil.copy((KIT / p).resolve(), files / Path(p).name)
    out = []
    for cid, photos in claims:
        c = copy.deepcopy(base)
        c["claim_id"] = cid
        c["attachments"] = [f"files/{Path(p).name}" for p in base["attachments"]] + \
                           [f"files/{p.name}" for p in photos]
        out.append(c)
    (tmp_path / "claims.json").write_text(json.dumps(out), encoding="utf-8")
    shutil.copy(KIT / "policies.json", tmp_path / "policies.json")
    res = run_batch(tmp_path / "claims.json", tmp_path / "policies.json", None,
                    RunConfig(use_detector=False, duplicate_signal=history))
    for r in res:
        assert r.validation.valid, r.validation.errors
    return {r.store.claim_id: r for r in res}


def _signals(res):
    return {s.signal_id: s for s in res.store.fraud.signal_details}


def test_exif_before_incident_is_a_cited_signal(tmp_path):
    (tmp_path / "files").mkdir()
    photo = _photo(tmp_path / "files" / "photo.jpg", 1, "2026:10:01 10:00:00")
    res = _run(tmp_path, [("CLM-T-1", [photo])])["CLM-T-1"]
    ev = res.store.get("ev-image-photo-2")
    assert ev.attributes["capture_date"] == "2026-10-01"
    sig = _signals(res)["photo_predates_incident"]
    assert sig.evidence_ids == ["ev-image-photo-2", "ev-form-incident-date"]
    assert "ev-image-photo-2" in res.decision.citations
    assert res.decision.route != "automatic"


def test_exif_after_incident_is_not_a_signal(tmp_path):
    (tmp_path / "files").mkdir()
    photo = _photo(tmp_path / "files" / "photo.jpg", 1, "2026:11:18 09:30:00")
    res = _run(tmp_path, [("CLM-T-1", [photo])])["CLM-T-1"]
    assert res.store.get("ev-image-photo-2").attributes["capture_date"] == "2026-11-18"
    assert "photo_predates_incident" not in _signals(res)


def test_same_photo_resized_in_another_claim_is_flagged(tmp_path):
    (tmp_path / "files").mkdir()
    a = _photo(tmp_path / "files" / "a.jpg", 7)
    b = _photo(tmp_path / "files" / "b.jpg", 7, size=(560, 420))  # same scene, re-encoded: different bytes
    res = _run(tmp_path, [("CLM-T-1", [a]), ("CLM-T-2", [b])])
    assert "photo_reused" not in _signals(res["CLM-T-1"])  # first occurrence
    sig = _signals(res["CLM-T-2"])["photo_reused"]
    assert sig.evidence_ids == ["ev-image-b-2-phash"] and "CLM-T-1" in sig.description
    assert "ev-image-b-2-phash" in res["CLM-T-2"].decision.citations
    assert "phash" not in res["CLM-T-2"].store.get("ev-image-b-2").attributes  # one pHash per photo


def test_different_photos_are_not_flagged(tmp_path):
    (tmp_path / "files").mkdir()
    a = _photo(tmp_path / "files" / "a.jpg", 7)
    b = _photo(tmp_path / "files" / "b.jpg", 8)
    res = _run(tmp_path, [("CLM-T-1", [a]), ("CLM-T-2", [b])])
    assert "photo_reused" not in _signals(res["CLM-T-2"])


def test_identical_file_is_the_duplicate_signal_not_photo_reuse(tmp_path):
    (tmp_path / "files").mkdir()
    a = _photo(tmp_path / "files" / "a.jpg", 7)
    res = _run(tmp_path, [("CLM-T-1", [a]), ("CLM-T-2", [a])])
    sigs = _signals(res["CLM-T-2"])
    assert "photo_reused" not in sigs and "duplicate_document" in sigs


def test_reuse_signal_off_without_claim_history(tmp_path):
    (tmp_path / "files").mkdir()
    a = _photo(tmp_path / "files" / "a.jpg", 7)
    b = _photo(tmp_path / "files" / "b.jpg", 7, size=(560, 420))
    res = _run(tmp_path, [("CLM-T-1", [a]), ("CLM-T-2", [b])], history=False)
    assert "photo_reused" not in _signals(res["CLM-T-2"])


def test_kit_svg_cases_have_no_photo_metadata(kit_results):
    for r in kit_results.values():
        for e in r.store.by_source("image"):
            assert "phash" not in e.attributes and "capture_date" not in e.attributes
        assert not {"photo_reused", "photo_predates_incident"} & set(_signals(r))
