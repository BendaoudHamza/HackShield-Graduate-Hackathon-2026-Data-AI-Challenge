"""Vision: severity rule and evidence attributes (fake detections, no ultralytics), the
"vision model unavailable" path, and an integration test that needs the real model."""

import builtins
import importlib.util
import io
import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from vericlaim import vision
from vericlaim.agents import DocumentAgent, FormAgent, PolicyAgent
from vericlaim.agents.image import ImageAgent, SvgMetadataReader, YoloDamageDetector
from vericlaim.config import DAMAGE_MODEL_PATH, REPO_ROOT
from vericlaim.facts import detect_findings, extract_facts, missing_required_evidence
from vericlaim.models import Evidence, EvidenceStore
from vericlaim.orchestrator import run_claim

W, H = 1000, 800
PHOTO_CLAIMS = REPO_ROOT / "data" / "demo-photo-claims"


def det(cls: str, conf: float, box: tuple[float, float, float, float]) -> vision.Detection:
    return vision.make_detection(cls, conf, box, W, H)


def test_class_names_come_from_classes_json() -> None:
    assert vision.class_names() == {
        0: "scratch",
        1: "dent",
        2: "crack",
        3: "missing_part",
        4: "broken_lamp",
        5: "puncture",
        6: "broken_glass",
    }


@pytest.mark.parametrize(
    ("dets", "expected"),
    [
        ([], "none"),
        ([det("scratch", 0.6, (0, 0, 100, 100))], "minor"),  # 1.25 % of the photo
        ([det("scratch", 0.6, (0, 0, 300, 200))], "moderate"),  # 7.5 %: too large for minor
        ([det("dent", 0.8, (0, 0, 100, 100))], "moderate"),  # not only scratches
        ([det("dent", 0.8, (0, 0, 500, 400))], "severe"),  # 25 % of the photo
        ([det("broken_glass", 0.4, (0, 0, 50, 50))], "severe"),
        ([det("missing_part", 0.4, (0, 0, 50, 50))], "severe"),
        ([det("scratch", 0.5, (i * 60, 0, i * 60 + 50, 50)) for i in range(4)], "severe"),  # 4 regions
    ],
)
def test_severity_rule(dets: list[vision.Detection], expected: str) -> None:
    assert vision.summarize(dets, W, H)["severity"] == expected


def test_summary_attributes_and_text() -> None:
    dets = [det("scratch", 0.47, (0, 0, 100, 100)), det("dent", 0.81, (600, 500, 900, 790))]
    attrs = vision.summarize(dets, W, H)
    assert attrs["method"] == "yolo11s"
    assert attrs["damage_detected"] is True
    assert attrs["damage_types"] == ["dent", "scratch"]
    assert attrs["n_regions"] == 2
    assert attrs["max_confidence"] == 0.81
    assert attrs["image_region"] == "right-bottom"  # largest box: the dent
    assert "not a car part" in attrs["image_region_note"]
    assert attrs["total_damage_area_pct"] == pytest.approx(1.25 + 10.875, abs=0.01)
    assert vision.describe(attrs) == "2 damage regions detected (dent 0.81, scratch 0.47), severity moderate"
    assert vision.evidence_confidence(attrs) == 0.81


def test_no_detection_uses_documented_confidence() -> None:
    attrs = vision.summarize([], W, H)
    assert attrs["damage_detected"] is False and attrs["severity"] == "none"
    assert vision.evidence_confidence(attrs) == vision.NO_DETECTION_CONFIDENCE
    assert vision.describe(attrs).startswith("No damage region detected")


def test_device_defaults_to_cpu(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VERICLAIM_DEVICE", raising=False)
    assert vision.device() == "cpu"
    monkeypatch.setenv("VERICLAIM_DEVICE", "cuda:0")
    assert vision.device() == "cuda:0"


def test_draw_detections_scales_boxes_and_returns_jpeg() -> None:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (2560, 1600), "white").save(buf, format="PNG")
    out = vision.draw_detections(
        buf.getvalue(), [{"box": [100, 100, 900, 700], "class": "dent", "confidence": 0.8}]
    )
    img = Image.open(io.BytesIO(out))
    assert img.format == "JPEG" and max(img.size) == 1280


# ---------------------------------------------------------------- privacy: stamp blur


def stamped_image(width: int = 800, height: int = 600) -> Any:
    """Gray photo with sharp 'text' stripes in the top-left stamp area and a control patch elsewhere."""
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (width, height), (128, 128, 128))
    draw = ImageDraw.Draw(img)
    for x in range(0, round(width * 0.3), 4):  # stamp: stripes in the top 8% x 30%
        draw.line([(x, 0), (x, round(height * 0.08))], fill="white", width=2)
    for x in range(width // 2, width // 2 + 200, 4):  # control patch, outside the stamp region
        draw.line([(x, height // 2), (x, height // 2 + 50)], fill="white", width=2)
    return img


def detail(img: Any, box: tuple[int, int, int, int]) -> float:
    """Mean absolute difference between horizontal neighbours: high for text, ~0 once blurred."""
    import numpy as np

    a = np.asarray(img.convert("L").crop(box), dtype=float)
    return float(np.abs(np.diff(a, axis=1)).mean())


def to_jpeg(img: Any) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=95)
    return buf.getvalue()


STAMP_BOX = (0, 0, 240, 48)  # the stamp stripes of stamped_image()
CONTROL_BOX = (400, 300, 600, 350)


def test_blur_stamp_removes_text_detail_and_leaves_the_rest() -> None:
    import numpy as np

    img = stamped_image()
    out = vision.blur_stamp(img)
    assert detail(img, STAMP_BOX) > 20
    assert detail(out, STAMP_BOX) < 0.1 * detail(img, STAMP_BOX)
    w, h = round(800 * vision.STAMP_REGION[0]), round(600 * vision.STAMP_REGION[1])
    assert np.array_equal(np.asarray(out)[h:, :], np.asarray(img)[h:, :])  # below the region
    assert np.array_equal(np.asarray(out)[:h, w:], np.asarray(img)[:h, w:])  # right of the region


def test_stamp_region_is_configurable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VERICLAIM_STAMP_REGION", raising=False)
    assert vision.stamp_region() == (0.45, 0.12)
    monkeypatch.setenv("VERICLAIM_STAMP_REGION", "0.2,0.05")
    assert vision.stamp_region() == (0.2, 0.05)
    out = vision.blur_stamp(stamped_image())
    assert detail(out, (200, 0, 240, 48)) > 20  # outside the smaller region: still sharp
    monkeypatch.setenv("VERICLAIM_STAMP_REGION", "garbage")
    assert vision.stamp_region() == vision.STAMP_REGION


def test_draw_detections_blurs_the_stamp_by_default() -> None:
    from PIL import Image

    data = to_jpeg(stamped_image())
    shown = Image.open(io.BytesIO(vision.draw_detections(data, [])))
    raw = Image.open(io.BytesIO(vision.draw_detections(data, [], blur=False)))
    assert detail(raw, STAMP_BOX) > 20
    assert detail(shown, STAMP_BOX) < 0.1 * detail(raw, STAMP_BOX)
    assert detail(shown, CONTROL_BOX) == pytest.approx(detail(raw, CONTROL_BOX), rel=0.05)
    report = Image.open(io.BytesIO(vision.privacy_copy(data)))
    assert detail(report, STAMP_BOX) < 0.1 * detail(raw, STAMP_BOX)


def test_annotated_copy_written_to_results_is_blurred(tmp_path: Path) -> None:
    from types import SimpleNamespace

    from PIL import Image

    from vericlaim.orchestrator import _write_annotated

    photo = tmp_path / "photo.jpg"
    photo.write_bytes(to_jpeg(stamped_image()))
    ev = Evidence(
        evidence_id="ev-image-photo",
        source_type="image",
        source_ref="photo.jpg#yolo11s",
        claim="p",
        confidence=0.8,
        attributes={"method": "yolo11s", "detections": []},
    )
    claim = SimpleNamespace(attachments=[SimpleNamespace(path=photo, exists=True, readable=True)])
    written = _write_annotated(
        SimpleNamespace(store=SimpleNamespace(evidences=[ev])), claim, tmp_path / "out"
    )
    out = Image.open(written["vision:photo"])
    assert detail(out, STAMP_BOX) < 0.1 * detail(stamped_image(), STAMP_BOX)
    assert photo.read_bytes() == to_jpeg(stamped_image())  # the source photo is untouched


# ---------------------------------------------------------------- rules on YOLO evidence


def _store_with(image_attrs: dict[str, Any], description: str = "Collision on the side.") -> EvidenceStore:
    words = ["major", "extensive"] if "major" in description.lower() else []
    evs = [
        Evidence(
            evidence_id="ev-form-incident-type",
            source_type="form",
            claim="t",
            confidence=1.0,
            attributes={"incident_type": "collision"},
        ),
        Evidence(
            evidence_id="ev-form-description",
            source_type="form",
            claim="d",
            confidence=1.0,
            attributes={
                "severity_words": words,
                "severity_hint": "major" if words else None,
                "present": True,
            },
        ),
        Evidence(
            evidence_id="ev-pdf-estimate-amount",
            source_type="pdf",
            claim="a",
            confidence=0.99,
            attributes={"estimate_amount_eur": 900.0},
        ),
        Evidence(
            evidence_id="ev-image-photo",
            source_type="image",
            claim="p",
            confidence=0.7,
            attributes=image_attrs,
        ),
    ]
    return EvidenceStore(
        claim_id="T", evidences=evs, fraud={"score": 0, "signals": []}, consistency={"status": "consistent"}
    )


def test_yolo_damage_counts_as_a_damaged_image() -> None:
    attrs = vision.summarize([det("dent", 0.8, (0, 0, 300, 300))], W, H)
    f = extract_facts(_store_with(attrs))
    assert [i.evidence_id for i in f.damaged_images] == ["ev-image-photo"]
    assert f.images[0].n_regions == 1
    assert missing_required_evidence(f) == []


def test_yolo_no_detection_triggers_c03_gap() -> None:
    f = extract_facts(_store_with(vision.summarize([], W, H)))
    assert "an image showing damage" in missing_required_evidence(f)


def test_major_words_vs_minor_photo_is_a_severity_mismatch() -> None:
    attrs = vision.summarize([det("scratch", 0.6, (0, 0, 100, 100))], W, H)
    codes = {x.code: x for x in detect_findings(extract_facts(_store_with(attrs, "Major damage")))}
    assert "severity_mismatch" in codes
    assert "1 detected region of minor severity" in codes["severity_mismatch"].description


def test_major_words_vs_severe_photo_is_consistent() -> None:
    attrs = vision.summarize([det("dent", 0.8, (0, 0, 600, 500))], W, H)
    codes = {x.code for x in detect_findings(extract_facts(_store_with(attrs, "Major damage")))}
    assert "severity_mismatch" not in codes


# ---------------------------------------------------------------- unavailable path


def _photo_claim(tmp_path: Path) -> Path:
    """A collision claim with one PNG photo (no VehiDE needed)."""
    from PIL import Image

    (tmp_path / "attachments").mkdir(parents=True)
    Image.new("RGB", (64, 48), "gray").save(tmp_path / "attachments" / "photo.png")
    shutil.copy(
        PHOTO_CLAIMS / "attachments" / "PHO-001-estimate.txt", tmp_path / "attachments" / "estimate.txt"
    )
    claims = json.loads((PHOTO_CLAIMS / "claims.json").read_text(encoding="utf-8"))[:1]
    claims[0]["attachments"] = ["attachments/photo.png", "attachments/estimate.txt"]
    (tmp_path / "claims.json").write_text(json.dumps(claims), encoding="utf-8")
    shutil.copy(PHOTO_CLAIMS / "policies.json", tmp_path / "policies.json")
    return tmp_path / "claims.json"


def _agents(detector: YoloDamageDetector) -> list:
    return [FormAgent(), DocumentAgent(), ImageAgent([detector, SvgMetadataReader()]), PolicyAgent()]


def test_missing_model_routes_photo_claim_to_human_review(tmp_path: Path) -> None:
    claims = _photo_claim(tmp_path / "in")
    res = run_claim(
        claims, "PHO-001", out_root=tmp_path / "out", agents=_agents(YoloDamageDetector(tmp_path / "x.pt"))
    )
    image = next(a for a in res.trace["agents"] if a["agent"] == "image")
    assert image["status"] == "vision_model_unavailable"
    assert "model file not found" in image["detail"]
    assert res.trace["vision"]["vision_model_unavailable"] is True
    assert not [e for e in res.store.evidences if e.source_type == "image"]
    assert res.decision.route == "human_review"
    assert res.decision.rule_fired == "R4_missing_evidence"
    assert "C-03" in res.decision.citations
    saved = json.loads((tmp_path / "out" / "PHO-001" / "trace.json").read_text(encoding="utf-8"))
    assert saved["vision"]["vision_model_unavailable"] is True


def test_ultralytics_import_error_is_vision_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = tmp_path / "fake.pt"
    fake_model.write_bytes(b"not a model")
    real_import = builtins.__import__

    def no_ultralytics(name: str, *args: Any, **kwargs: Any) -> Any:
        if name.startswith("ultralytics"):
            raise ImportError("simulated: ultralytics not installed")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_ultralytics)
    vision._load.cache_clear()
    claims = _photo_claim(tmp_path / "in")
    res = run_claim(claims, "PHO-001", out_root=None, agents=_agents(YoloDamageDetector(fake_model)))
    image = next(a for a in res.trace["agents"] if a["agent"] == "image")
    assert image["status"] == "vision_model_unavailable"
    assert "ultralytics cannot be imported" in image["detail"]
    assert res.decision.route == "human_review"
    vision._load.cache_clear()


def test_warm_up_reports_unavailable_model(tmp_path: Path) -> None:
    state = vision.warm_up(tmp_path / "missing.pt")
    assert state["status"] == "unavailable" and "model file not found" in state["reason"]
    assert state["device"] == "cpu"


def test_trace_separates_model_load_from_inference(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Fake model: the detector reads the original photo path; trace.json gets both timings."""
    seen: list[Path] = []

    def fake_detect(path: Path, model_path: Path) -> tuple[list[vision.Detection], int, int]:
        seen.append(Path(path))
        return [vision.make_detection("dent", 0.8, (0, 0, 32, 24), 64, 48)], 64, 48

    monkeypatch.setattr(vision, "load_model", lambda model_path: object())
    monkeypatch.setattr(vision, "load_stats", lambda model_path=None: {"load_ms": 2000.0, "warmup_ms": 300.0})
    monkeypatch.setattr(vision, "detect", fake_detect)
    claims = _photo_claim(tmp_path / "in")
    res = run_claim(claims, "PHO-001", out_root=tmp_path / "out", agents=_agents(YoloDamageDetector()))
    assert res.decision.route == "automatic"  # the fake dent counts as a damaged photo
    assert seen == [tmp_path / "in" / "attachments" / "photo.png"]  # the original file, not a blurred copy
    timing = json.loads((tmp_path / "out" / "PHO-001" / "trace.json").read_text(encoding="utf-8"))["vision"][
        "timing"
    ]
    assert set(timing) == {
        "model_preloaded",
        "model_load_ms",
        "inference_ms",
        "inference_ms_total",
        "process_model_load",
    }
    assert timing["model_preloaded"] is True
    assert list(timing["inference_ms"]) == ["photo.png"]
    assert timing["process_model_load"] == {"load_ms": 2000.0, "warmup_ms": 300.0}


# ---------------------------------------------------------------- integration (real model, CPU)

HAS_VISION = DAMAGE_MODEL_PATH.is_file() and importlib.util.find_spec("ultralytics") is not None
DENT_PHOTO = REPO_ROOT / "data" / "vehide" / "validation" / "validation" / "02012020_082354image536102.jpg"


@pytest.mark.skipif(
    not (HAS_VISION and DENT_PHOTO.is_file()), reason="needs the model, ultralytics and VehiDE"
)
def test_yolo_on_a_vehide_test_photo_cpu(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VERICLAIM_DEVICE", raising=False)
    res = run_claim(PHOTO_CLAIMS / "claims.json", "PHO-001", out_root=tmp_path)
    ev = next(e for e in res.store.evidences if e.source_type == "image")
    assert ev.attributes["method"] == "yolo11s"
    assert ev.evidence_id == "ev-image-02012020-082354image536102"
    assert res.trace["vision"]["device"] == "cpu"
    annotated = tmp_path / "PHO-001" / "vision" / "02012020_082354image536102_pred.jpg"
    assert annotated.is_file() and annotated.stat().st_size > 1000
    # the detector ran on the original pixels: same detections as a direct call on the file
    direct, _, _ = vision.detect(DENT_PHOTO)
    assert ev.attributes["detections"] == [d.to_dict() for d in sorted(direct, key=lambda d: -d.confidence)]
    # the written copy has the plate stamp blurred
    from PIL import Image

    stamp = (0, 0, 220, 45)  # the stamp text on this 800x600 photo
    original = Image.open(DENT_PHOTO)
    assert detail(Image.open(annotated), stamp) < 0.35 * detail(original, stamp)
    timing = res.trace["vision"]["timing"]
    assert list(timing["inference_ms"]) == [DENT_PHOTO.name] and timing["inference_ms_total"] > 0
