"""Tests de l'agent images : cas normaux, degrades et sortie conforme au schema."""
import numpy as np
from PIL import Image

from vericlaim.agents.image_agent import Detection, analyze_image, severity_from_area
from vericlaim.config import SAMPLE_CLAIM_DIR
from vericlaim.schemas import EvidenceStore


class FakeDetector:
    def __init__(self, detections=None, fail=False):
        self.detections, self.fail = detections or [], fail

    def detect(self, path):
        if self.fail:
            raise RuntimeError("modele indisponible")
        return self.detections


def sharp_photo(path, size=(640, 480)):
    rng = np.random.default_rng(0)
    Image.fromarray(rng.integers(0, 255, (size[1], size[0], 3), dtype=np.uint8)).save(path)
    return path


def test_svg_with_damage():
    res = analyze_image(SAMPLE_CLAIM_DIR / "damage-left-side.svg")
    assert res.status == "ok"
    ev = res.evidences[0]
    assert ev.attributes["damage_detected"] and ev.attributes["zone"] == "portiere avant gauche"
    assert ev.attributes["severity"] == "moderate"


def test_svg_without_damage():
    for name in ("damage-front-bumper.svg", "damage-rear-view.svg"):
        res = analyze_image(SAMPLE_CLAIM_DIR / name)
        assert res.status == "ok" and res.evidences[0].attributes["damage_detected"] is False


def test_missing_file_is_invalid_input(tmp_path):
    res = analyze_image(tmp_path / "absente.jpg")
    assert res.status == "invalid_input" and not res.evidences


def test_unsupported_format(tmp_path):
    f = tmp_path / "x.gif"
    f.write_bytes(b"GIF89a")
    assert analyze_image(f).status == "invalid_input"


def test_corrupted_file_is_low_quality(tmp_path):
    f = tmp_path / "casse.jpg"
    f.write_bytes(b"pas une image")
    res = analyze_image(f, detector=FakeDetector())
    assert res.status == "low_quality" and not res.evidences


def test_blurry_photo_is_low_quality_and_not_analyzed(tmp_path):
    f = tmp_path / "floue.jpg"
    Image.new("RGB", (640, 480), (120, 120, 120)).save(f)
    det = FakeDetector([Detection("bosse", 0.9, 0.02, (0.5, 0.5))])
    res = analyze_image(f, detector=det)
    assert res.status == "low_quality"
    assert all(not e.attributes.get("damage_detected") for e in res.evidences)  # aucune conclusion inventee


def test_detections_become_evidences(tmp_path):
    f = sharp_photo(tmp_path / "photo.jpg")
    det = FakeDetector([Detection("bosse", 0.82, 0.02, (0.2, 0.8)),
                        Detection("vitre_brisee", 0.55, 0.10, (0.5, 0.2))])
    res = analyze_image(f, detector=det)
    assert res.status == "ok"
    damage = [e for e in res.evidences if e.attributes.get("damage_detected")]
    assert [e.attributes["damage_type"] for e in damage] == ["bosse", "vitre_brisee"]
    assert damage[0].attributes["severity"] == "moderate" and damage[1].attributes["severity"] == "severe"
    # Les preuves s'inserent dans un EvidenceStore valide (ids uniques et conformes)
    store = EvidenceStore(claim_id="T", evidences=res.evidences,
                          fraud={"score": 0, "signals": []}, consistency={"status": "consistent", "issues": []})
    assert len(store.ids()) == len(res.evidences)


def test_no_detection_is_weak_evidence(tmp_path):
    res = analyze_image(sharp_photo(tmp_path / "rien.jpg"), detector=FakeDetector([]))
    ev = res.evidences[-1]
    assert ev.attributes["damage_detected"] is False and ev.confidence <= 0.6


def test_model_unavailable_is_extraction_failed(tmp_path):
    res = analyze_image(sharp_photo(tmp_path / "p.jpg"), detector=FakeDetector(fail=True))
    assert res.status == "extraction_failed" and res.issues


def test_severity_thresholds():
    assert severity_from_area(0) == "none"
    assert severity_from_area(0.001) == "minor"
    assert severity_from_area(0.01) == "moderate"
    assert severity_from_area(0.2) == "severe"
