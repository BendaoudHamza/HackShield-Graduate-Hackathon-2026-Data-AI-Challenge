"""Integration du modele de vision (faux modele : toujours execute ; vrai modele : si disponible)."""

import pytest
from PIL import Image, ImageDraw

from vericlaim import vision
from vericlaim.vision import DamagePrediction
from tests.conftest import ROOT


class FakeModel:
    name = "fake-vision"

    def __init__(self, damaged: bool):
        self.damaged = damaged

    def predict(self, image_path):
        return DamagePrediction(damaged=self.damaged, severity="moderate" if self.damaged else "none",
                                zones=[], labels=["dent"] if self.damaged else [], confidence=0.9,
                                model_name=self.name)


def _photo(path):
    img = Image.new("RGB", (640, 480), (190, 195, 200))
    d = ImageDraw.Draw(img)
    for i in range(0, 640, 16):
        d.line([(i, 0), (639 - i, 479)], fill=(40, 60, 120), width=3)
    img.save(path)


@pytest.fixture
def fake_model():
    yield lambda m: vision.set_damage_model(m)
    vision.set_damage_model(None)


def test_photo_damage_detected_but_zone_unknown_goes_to_human(pipeline, make_claim, tmp_path, fake_model):
    _photo(tmp_path / "photo.jpg")
    fake_model(FakeModel(damaged=True))
    res = pipeline.run_file(make_claim(attachments=["photo.jpg", "repair-estimate.txt"]))
    img = next(e for e in res.evidence_store.evidences if e.attributes.get("kind") == "image_damage")
    assert img.attributes["damaged"] is True and img.attributes["labels"] == ["dent"]
    # une photo ne dit pas de quel cote est le dommage : controle de zone non executable -> revue humaine
    assert res.evidence_store.consistency.checks["zone_image_estimate"] == "not_executed"
    assert res.decision.decision == "covered" and res.decision.route == "human_review"


def test_photo_without_damage_is_not_accepted(pipeline, make_claim, tmp_path, fake_model):
    _photo(tmp_path / "photo.jpg")
    fake_model(FakeModel(damaged=False))
    d = pipeline.run_file(make_claim(attachments=["photo.jpg", "repair-estimate.txt"])).decision
    assert d.route == "human_review" and d.decision == "undetermined"


def test_declared_view_consistent_enables_zone_check(pipeline, make_claim, tmp_path, fake_model):
    """Prise de vue guidee : la vue declaree rend le controle de zone executable."""
    _photo(tmp_path / "photo.jpg")
    fake_model(FakeModel(damaged=True))
    res = pipeline.run_file(make_claim(attachments=[{"path": "photo.jpg", "view": "front_left"},
                                                    "repair-estimate.txt"]))   # devis : aile avant gauche
    img = next(e for e in res.evidence_store.evidences if e.attributes.get("kind") == "image_damage")
    assert img.attributes["zones_source"] == "declared_view"
    assert set(img.attributes["zones"]) == {"front", "left"}
    assert img.confidence <= 0.75                       # zone non verifiee visuellement : confiance plafonnee
    assert "non verifiee visuellement" in img.claim
    assert res.evidence_store.consistency.checks["zone_image_estimate"] == "passed"
    assert res.decision.decision == "covered" and res.decision.route == "automatic"


def test_declared_view_contradicting_estimate_goes_to_fraud_review(pipeline, make_claim, tmp_path, fake_model):
    _photo(tmp_path / "photo.jpg")
    fake_model(FakeModel(damaged=True))
    res = pipeline.run_file(make_claim(attachments=[{"path": "photo.jpg", "view": "rear_right"},
                                                    "repair-estimate.txt"]))
    assert res.evidence_store.consistency.checks["zone_image_estimate"] == "failed"
    assert res.decision.route == "fraud_review"
    assert "Aucune conclusion de fraude" in res.decision.explanation   # verification, pas accusation


def test_declared_view_never_rescues_a_photo_without_damage(pipeline, make_claim, tmp_path, fake_model):
    _photo(tmp_path / "photo.jpg")
    fake_model(FakeModel(damaged=False))
    d = pipeline.run_file(make_claim(attachments=[{"path": "photo.jpg", "view": "front_left"},
                                                  "repair-estimate.txt"])).decision
    assert d.route != "automatic"


def test_real_vehide_model_if_available():
    pytest.importorskip("torchvision")
    model_path = ROOT / "models" / "vehide_head"
    sample = sorted((ROOT / "data" / "vehide" / "validation" / "validation").glob("*.jpg"))[:3]
    if not model_path.with_suffix(".npz").exists() or not sample:
        pytest.skip("modele VehiDE ou images de validation absents")
    from vericlaim.vision_vehide import load_model

    m = load_model(model_path)
    for p in sample:
        pred = m.predict(str(p))
        assert pred.model_name == "vehide-mobilenetv3-linear"
        assert 0.5 <= pred.confidence <= 1.0
        assert pred.zones == []
