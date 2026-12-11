"""Damage detector on raster photos: load checks (weights, SHA-256, ultralytics), per-class thresholds, support
levels (D-10/D-14: strong / weak scratch-only / none) and determinism. The 4 kit cases are SVG-only and unaffected."""

import copy
import importlib.util
import json
import shutil
import sys
from pathlib import Path

import pytest

from tests.conftest import KIT, kit_claims
from vericlaim.contract.index import ContractIndex
from vericlaim.ingest.adapters import load_claims, load_policies
from vericlaim.models import Attachment
from vericlaim.orchestrator import RunConfig, run_claim
from vericlaim.specialists import vision_yolo
from vericlaim.specialists.image import run_image
from vericlaim.specialists.vision_yolo import apply_thresholds, load_detector_checked

needs_imagehash = pytest.mark.skipif(importlib.util.find_spec("imagehash") is None,
                                     reason="the pHash evidence needs the photos extra (imagehash)")

# Same values as config/vision_thresholds.yaml (checked by test_config_file_matches_priors).
PRIORS = {"broken lamp": 0.25, "missing part": 0.25, "dent": 0.40, "tear": 0.50, "puncture": 0.25,
          "scratch": 0.50, "broken glass": 0.25}
WEAK = {"scratch"}
SHA = "0" * 64


def _det(cls: str, conf: float, box=(10.0, 10.0, 60.0, 60.0)) -> dict:
    return {"class": cls, "confidence": conf, "box_xyxy": list(box), "area_fraction": 0.01}


class FakeDetector:
    """Stands in for YoloDamageDetector: fixed raw output, real threshold and support mapping."""

    weights, sha256 = Path("fake.pt"), SHA

    def __init__(self, raw: list[dict]):
        self.raw = raw

    def detect(self, _path):
        kept, support = apply_thresholds(self.raw, PRIORS, WEAK)
        return {"detections": kept, "support": support, "model": "fake.pt", "model_sha256": SHA, "imgsz": 640}


def _photo(path: Path) -> Path:
    from PIL import Image, ImageDraw

    im = Image.new("RGB", (640, 480), "white")
    draw = ImageDraw.Draw(im)
    for i in range(0, 640, 16):
        draw.line([(i, 0), (640 - i, 480)], fill=(i % 255, 60, 120), width=3)
    im.save(path, format="JPEG", quality=90)
    return path


def _att(path: Path) -> Attachment:
    return Attachment(attachment_id="att-1", path=path.name, declared_type="image", resolved_path=str(path),
                      exists=True, readable=True, detected_type="raster")


# --- load checks: any failure means "not analysed", with the reason ----------------------------------------------

def _weights(tmp_path: Path, recorded: str | None = "match") -> tuple[Path, Path]:
    w = tmp_path / "vehide_yolo26s.pt"
    w.write_bytes(b"not a real model")
    hf = tmp_path / "weights.sha256"
    if recorded is not None:
        digest = vision_yolo.sha256_of(w) if recorded == "match" else "f" * 64
        hf.write_text(f"{digest} *{w.name}\n", encoding="utf-8")
    return w, hf


def test_missing_weights_not_analysed(tmp_path):
    det, why = load_detector_checked(tmp_path / "absent.pt", tmp_path / "weights.sha256")
    assert det is None and why.startswith("weights not found")


def test_hash_mismatch_not_analysed(tmp_path):
    w, hf = _weights(tmp_path, recorded="other")
    det, why = load_detector_checked(w, hf)
    assert det is None and why.startswith("SHA-256 mismatch")


def test_unrecorded_hash_not_analysed(tmp_path):
    w, hf = _weights(tmp_path, recorded=None)
    det, why = load_detector_checked(w, hf)
    assert det is None and "no recorded SHA-256" in why


def test_ultralytics_missing_not_analysed(tmp_path, monkeypatch):
    w, hf = _weights(tmp_path)
    monkeypatch.setitem(sys.modules, "ultralytics", None)  # makes `import ultralytics` raise ImportError
    det, why = load_detector_checked(w, hf)
    assert det is None and why.startswith("ultralytics not installed")


def test_committed_weights_match_recorded_hash():
    w = vision_yolo.DEFAULT_WEIGHTS
    assert vision_yolo.sha256_of(w) == vision_yolo.expected_sha256(w)


@needs_imagehash
def test_not_analysed_photo_records_the_reason(tmp_path):
    out = run_image(_att(_photo(tmp_path / "p.jpg")), 1, None, "SHA-256 mismatch for vehide_yolo26s.pt")
    e, ph = out.evidences  # photo evidence, then its pHash evidence
    assert ph.evidence_id == "ev-image-p-phash" and ph.confidence == 1.0 and "phash" not in e.attributes
    assert out.stage.status == "skipped" and "SHA-256 mismatch" in out.stage.message
    assert e.attributes["not_analysed_reason"].startswith("SHA-256 mismatch")
    assert (e.attributes["source"], e.attributes["vision"], e.attributes["damage_visible"]) == ("none", False, None)


def test_pipeline_reports_why_vision_did_not_run(tmp_path, monkeypatch):
    monkeypatch.setenv("VERICLAIM_YOLO_WEIGHTS", str(tmp_path / "absent.pt"))
    loaded, policies = _case(tmp_path, "photo.jpg")
    det, why = load_detector_checked()
    res = run_claim(loaded, policies, ContractIndex(), RunConfig(), det, detector_reason=why)
    (stage,) = [s for s in res.store.stage_results if s.stage == "image_agent"]
    assert stage.status == "skipped" and "weights not found" in stage.message


# --- thresholds and support mapping ---------------------------------------------------------------------------

def test_config_file_matches_priors():
    pytest.importorskip("yaml")
    cfg = vision_yolo.load_thresholds()
    assert cfg["thresholds"] == PRIORS and cfg["weak_classes"] == WEAK and cfg["imgsz"] == 640


@pytest.mark.parametrize("raw, support, kept", [
    ([_det("dent", 0.45)], "strong", ["dent"]),
    ([_det("dent", 0.39)], "none", []),  # below the dent prior
    ([_det("broken glass", 0.26)], "strong", ["broken glass"]),
    ([_det("scratch", 0.70)], "weak", ["scratch"]),
    ([_det("scratch", 0.70), _det("scratch", 0.55, (70, 70, 90, 90))], "weak", ["scratch", "scratch"]),
    ([_det("scratch", 0.45)], "none", []),  # below the scratch prior
    ([_det("scratch", 0.90), _det("tear", 0.52)], "strong", ["scratch", "tear"]),
    ([_det("scratch", 0.90), _det("tear", 0.48)], "weak", ["scratch"]),
    ([_det("unknown class", 0.99)], "none", []),  # fail closed
    ([], "none", []),
])
def test_threshold_and_support_mapping(raw, support, kept):
    dets, s = apply_thresholds(raw, PRIORS, WEAK)
    assert s == support and [d["class"] for d in dets] == kept
    assert all(d["threshold"] == PRIORS[d["class"]] for d in dets)


@needs_imagehash
def test_evidence_per_detection(tmp_path):
    raw = [_det("scratch", 0.62, (5, 5, 40, 20)), _det("dent", 0.81), _det("tear", 0.30)]
    out = run_image(_att(_photo(tmp_path / "p.jpg")), 1, FakeDetector(raw))
    photo, *dets, ph = out.evidences
    assert ph.evidence_id == "ev-image-p-phash" and ph.attributes["photo_evidence"] == photo.evidence_id
    assert photo.attributes["support"] == "strong" and photo.attributes["damage_visible"] is True
    assert photo.attributes["detection_evidence"] == ["ev-image-p-det-1", "ev-image-p-det-2"]
    assert photo.attributes["zones"] == [] and "severity" not in photo.attributes  # no zone or severity from YOLO
    assert [d.attributes["class"] for d in dets] == ["dent", "scratch"]  # tear 0.30 < 0.50 dropped; sorted
    for d in dets:
        a = d.attributes
        assert (a["source"], a["vision"], d.method) == ("vision", True, "vision_model")
        assert a["model_sha256"] == SHA and a["threshold"] == PRIORS[a["class"]] and len(a["box_xyxy"]) == 4
        assert d.confidence >= a["threshold"]
        assert not {"damage_visible", "phash", "capture_date", "zones", "severity"} & set(a)


# --- decisions: strong supports R6, weak and none are missing support (never a contradiction) ------------------

def _case(tmp_path: Path, photo_name: str):
    """CLM-SYN-001 (covered, automatic with its SVG) with the SVG replaced by a raster photo."""
    files = tmp_path / "files"
    files.mkdir(exist_ok=True)
    c = copy.deepcopy(next(c for c in kit_claims() if c["claim_id"] == "CLM-SYN-001"))
    keep = [p for p in c["attachments"] if not p.endswith(".svg")]
    for p in keep:
        shutil.copy((KIT / p).resolve(), files / Path(p).name)
    _photo(files / photo_name)
    c["attachments"] = [f"files/{Path(p).name}" for p in keep] + [f"files/{photo_name}"]
    (tmp_path / "claims.json").write_text(json.dumps([c]), encoding="utf-8")
    shutil.copy(KIT / "policies.json", tmp_path / "policies.json")
    return next(iter(load_claims(tmp_path / "claims.json"))), load_policies(tmp_path / "policies.json")


def _decide(tmp_path, raw):
    loaded, policies = _case(tmp_path, "photo.jpg")
    res = run_claim(loaded, policies, ContractIndex(), RunConfig(), FakeDetector(raw))
    assert res.validation.valid, res.validation.errors
    return res


def test_strong_photo_supports_automatic_decision(tmp_path):
    d = _decide(tmp_path, [_det("dent", 0.81)]).decision
    assert (d.decision, d.route) == ("covered", "automatic")


def test_scratch_only_photo_is_weak_and_goes_to_review(tmp_path):
    res = _decide(tmp_path, [_det("scratch", 0.92)])
    assert (res.decision.decision, res.decision.route) == ("undetermined", "human_review")
    assert "only scratches" in res.decision.explanation
    assert res.store.fraud.score == 0.0
    assert [(i.kind, i.materiality) for i in res.store.consistency.issue_details] == [("missing", "minor")]


def test_no_detection_is_missing_support_not_contradiction(tmp_path):
    res = _decide(tmp_path, [_det("scratch", 0.45)])  # below threshold: nothing kept
    assert (res.decision.decision, res.decision.route) == ("undetermined", "human_review")
    assert "a photo showing the declared damage" in res.decision.explanation
    assert res.store.fraud.score == 0.0 and res.decision.route != "fraud_review"
    assert [(i.kind, i.materiality) for i in res.store.consistency.issue_details] == [("missing", "minor")]


@needs_imagehash
def test_reused_photo_without_detections_keeps_fraud_confidence(tmp_path):
    """The reuse signal cites the pHash evidence (confidence 1.0), not the photo evidence of a photo with no
    detections (0.6, missing support): the fraud-review decision keeps the R3 confidence."""
    loaded, policies = _case(tmp_path, "photo.jpg")
    first = run_claim(loaded, policies, ContractIndex(), RunConfig(), FakeDetector([]))
    ph = first.store.get("ev-image-photo-phash")
    assert ph.confidence == 1.0 and first.store.get("ev-image-photo").confidence == 0.6
    history = [{"phash": ph.attributes["phash"], "sha256": "other", "claim_id": "CLM-EARLIER", "ref": "old.jpg"}]
    res = run_claim(loaded, policies, ContractIndex(), RunConfig(duplicate_signal=True), FakeDetector([]),
                    photo_history=history)
    assert res.validation.valid, res.validation.errors
    sig = next(s for s in res.store.fraud.signal_details if s.signal_id == "photo_reused")
    assert sig.evidence_ids == ["ev-image-photo-phash"]
    assert res.decision.route == "fraud_review" and res.decision.confidence == 0.9


# --- determinism ------------------------------------------------------------------------------------------------

def _dump(res) -> dict:
    d = res.store.model_dump(mode="json")
    for s in d["stage_results"]:
        s["duration_ms"] = 0.0
    return d


def test_same_image_twice_gives_identical_evidence_store(tmp_path):
    raw = [_det("dent", 0.81), _det("scratch", 0.66, (1, 2, 3, 4))]
    assert _dump(_decide(tmp_path, raw)) == _dump(_decide(tmp_path, raw))


def test_real_detector_is_deterministic(tmp_path):
    det, why = load_detector_checked()
    if det is None:
        pytest.skip(f"detector unavailable: {why}")
    import ultralytics

    for img in ("bus.jpg", "zidane.jpg"):  # bundled with ultralytics: not VehiDE images
        src = Path(ultralytics.__file__).parent / "assets" / img
        assert det.raw_detections(src) == det.raw_detections(src)
        a, b = run_image(_att(src), 1, det), run_image(_att(src), 1, det)
        assert [e.model_dump() for e in a.evidences] == [e.model_dump() for e in b.evidences]
        assert a.evidences[0].attributes["model_sha256"] == vision_yolo.expected_sha256(vision_yolo.DEFAULT_WEIGHTS)


def test_loading_the_detector_keeps_pillow_unpatched(tmp_path):
    """Ultralytics patches PIL.Image.open on import; a corrupted photo must still read as unreadable (D-19)."""
    det, why = load_detector_checked()
    if det is None:
        pytest.skip(f"detector unavailable: {why}")
    from PIL import Image, UnidentifiedImageError

    bad = tmp_path / "corrupt.png"
    bad.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + bytes(range(256)) * 4)
    with pytest.raises(UnidentifiedImageError):
        Image.open(bad)
    assert Image.open.__module__.startswith("PIL")


def test_real_detector_reads_by_content_not_extension(tmp_path):
    det, why = load_detector_checked()
    if det is None:
        pytest.skip(f"detector unavailable: {why}")
    import ultralytics

    src = Path(ultralytics.__file__).parent / "assets" / "zidane.jpg"
    renamed = tmp_path / "repair-estimate.pdf"
    shutil.copy(src, renamed)
    assert det.raw_detections(renamed) == det.raw_detections(src)
