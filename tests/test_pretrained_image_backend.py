"""Tests unitaires hors ligne pour PretrainedCarDamageBackend et CompositeImageAnalysisBackend.

Toute inférence YOLO est simulée via ``model_loader`` (aucun téléchargement ni poids requis).
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from PIL import Image

from vericlaim.adapters import EvidenceAdapter
from vericlaim.agents.image_analysis import (
    DEFAULT_MODEL_REPO_ID,
    DEFAULT_MODEL_REVISION,
    DEFAULT_WEIGHT_FILENAME,
    TARGET_DAMAGE_CLASSES,
    CompositeImageAnalysisBackend,
    ImageAnalysisAgent,
    ImageAnalysisConfig,
    PretrainedCarDamageBackend,
    PretrainedCarDamageConfig,
    SVGFixtureImageBackend,
    clear_pretrained_model_cache,
)
from vericlaim.schemas.evidence import ConsistencyReport, Evidence, EvidenceStore, FraudAssessment

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_SVG = REPO_ROOT / "data" / "sample-claim" / "damage-left-side.svg"

_CLASS_NAMES = {idx: name for idx, name in enumerate(TARGET_DAMAGE_CLASSES)}


class FakeBoxes:
    """Simule ``ultralytics.engine.results.Boxes`` sans dépendre de PyTorch."""

    def __init__(self, detections: list[tuple[list[float], float, int]]) -> None:
        self.xyxy = [d[0] for d in detections]
        self.conf = [d[1] for d in detections]
        self.cls = [d[2] for d in detections]

    def __len__(self) -> int:
        return len(self.xyxy)


class FakeYOLOModel:
    """Simule un modèle Ultralytics YOLO en enregistrant les appels de prédiction."""

    def __init__(
        self,
        detections: list[tuple[list[float], float, int]],
        *,
        names: dict[int, str] | None = None,
        raise_on_predict: Exception | None = None,
    ) -> None:
        self._detections = detections
        self.names = names if names is not None else dict(_CLASS_NAMES)
        self._raise_on_predict = raise_on_predict
        self.predict_calls: list[dict[str, Any]] = []

    def predict(
        self,
        *,
        source: str,
        conf: float,
        device: str,
        imgsz: int,
        verbose: bool = False,
    ) -> list[Any]:
        self.predict_calls.append(
            {"source": source, "conf": conf, "device": device, "imgsz": imgsz, "verbose": verbose}
        )
        if self._raise_on_predict is not None:
            raise self._raise_on_predict
        return [SimpleNamespace(boxes=FakeBoxes(self._detections), names=self.names)]


def _create_raster_image(path: Path, fmt: str, size: tuple[int, int] = (320, 240)) -> Path:
    img = Image.new("RGB", size, color=(120, 140, 160))
    img.save(path, format=fmt)
    return path


def _create_dummy_weights(tmp_path: Path) -> Path:
    weights = tmp_path / DEFAULT_WEIGHT_FILENAME
    weights.write_bytes(b"fake-weights-placeholder-for-offline-unit-test")
    return weights


def _base_store() -> EvidenceStore:
    return EvidenceStore(
        claim_id="CLM-IMG-TEST-01",
        domain="auto",
        evidences=[
            Evidence(
                evidence_id="ev-form-incident-date",
                source_type="form",
                source_ref="claim.json#incident/date",
                claim="Date déclarée : 2026-11-17.",
                confidence=1.0,
                attributes={"incident_date": "2026-11-17"},
            )
        ],
        fraud=FraudAssessment(score=0.0, signals=[]),
        consistency=ConsistencyReport(status="consistent", issues=[]),
    )


def test_svg_fixture_regression_standalone_and_composite(tmp_path):
    weights = _create_dummy_weights(tmp_path)
    fake_model = FakeYOLOModel([([10.0, 20.0, 100.0, 90.0], 0.85, 0)])
    raster_backend = PretrainedCarDamageBackend(
        PretrainedCarDamageConfig(model_path=weights),
        model_loader=lambda _p: fake_model,
        device_resolver=lambda: "cpu",
    )
    composite = CompositeImageAnalysisBackend(
        svg_backend=SVGFixtureImageBackend(),
        raster_backend=raster_backend,
    )
    agent = ImageAnalysisAgent(backend=composite)

    svg_out = agent.analyze(SAMPLE_SVG, source_ref="damage-left-side.svg")
    assert svg_out.status == "analyzed"
    assert svg_out.detected_damage is True
    assert svg_out.is_synthetic_fixture is True
    assert svg_out.vehicle_zone == "portiere avant gauche"
    assert svg_out.model_name == "vericlaim-svg-fixture-analyzer"
    # Le modèle raster ne doit jamais être appelé pour une fixture SVG.
    assert fake_model.predict_calls == []


@pytest.mark.parametrize(
    "filename,pil_fmt",
    [
        ("car.jpg", "JPEG"),
        ("car.jpeg", "JPEG"),
        ("car.png", "PNG"),
        ("car.webp", "WEBP"),
    ],
)
def test_raster_formats_supported_with_damage_detection(tmp_path, filename, pil_fmt):
    weights = _create_dummy_weights(tmp_path)
    img_path = _create_raster_image(tmp_path / filename, pil_fmt, size=(400, 300))
    fake_model = FakeYOLOModel([([25.5, 40.25, 210.75, 195.0], 0.8732, 0)])  # dent

    backend = PretrainedCarDamageBackend(
        PretrainedCarDamageConfig(model_path=weights, confidence_threshold=0.25),
        model_loader=lambda _p: fake_model,
        device_resolver=lambda: "cpu",
    )
    agent = ImageAnalysisAgent(backend=backend)
    out = agent.analyze(img_path, source_ref=filename)

    assert out.status == "analyzed"
    assert out.detected_damage is True
    assert out.is_synthetic_fixture is False
    assert out.damage_type == "dent"
    assert out.confidence == pytest.approx(0.8732)
    # Invariants épistémiques : jamais de gravité ni de panneau déduit d'une bbox/confiance
    assert out.severity == "unknown"
    assert out.vehicle_zone == "zone non identifiee"
    assert out.model_name == DEFAULT_MODEL_REPO_ID
    assert out.model_version == DEFAULT_MODEL_REVISION
    assert len(out.bounding_boxes) == 1
    box = out.bounding_boxes[0]
    assert (box.x_min, box.y_min, box.x_max, box.y_max) == (25.5, 40.25, 210.75, 195.0)
    assert box.label == "dent"
    assert box.confidence == pytest.approx(0.8732)
    assert out.extraction_metadata["device"] == "cpu"
    assert out.extraction_metadata["image_width"] == 400
    assert out.extraction_metadata["image_height"] == 300


def test_multiple_detections_sorted_and_bounding_boxes_clamped(tmp_path):
    weights = _create_dummy_weights(tmp_path)
    img_path = _create_raster_image(tmp_path / "multi.jpg", "JPEG", size=(200, 150))
    # Inclut coordonnées légèrement hors bornes et inversées pour tester le clamping sûr
    fake_model = FakeYOLOModel(
        [
            ([10.0, 15.0, 90.0, 80.0], 0.62, 1),  # scratch
            ([-5.0, 10.0, 240.0, 160.0], 0.91, 3),  # shattered_glass (plus confiant)
            ([120.0, 90.0, 100.0, 70.0], 0.74, 4),  # broken_lamp (inversé)
        ]
    )
    backend = PretrainedCarDamageBackend(
        PretrainedCarDamageConfig(model_path=weights),
        model_loader=lambda _p: fake_model,
        device_resolver=lambda: "cuda:0",
    )
    out = ImageAnalysisAgent(backend=backend).analyze(img_path, source_ref="multi.jpg")

    assert out.status == "analyzed"
    assert out.detected_damage is True
    assert out.confidence == pytest.approx(0.91)
    assert out.severity == "unknown"
    assert out.vehicle_zone == "zone non identifiee"
    assert out.damage_type == "shattered_glass, broken_lamp, scratch"
    assert [b.label for b in out.bounding_boxes] == ["shattered_glass", "broken_lamp", "scratch"]
    assert [b.confidence for b in out.bounding_boxes] == [0.91, 0.74, 0.62]
    # Coordonnées clampées dans [0, width] x [0, height] et ordonnées min <= max
    assert out.bounding_boxes[0].x_min == 0.0
    assert out.bounding_boxes[0].x_max == 200.0
    assert out.bounding_boxes[0].y_max == 150.0
    assert out.bounding_boxes[1].x_min == 100.0
    assert out.bounding_boxes[1].x_max == 120.0
    assert out.bounding_boxes[1].y_min == 70.0
    assert out.bounding_boxes[1].y_max == 90.0
    assert out.extraction_metadata["device"] == "cuda:0"


def test_no_detection_is_not_described_as_proof_of_no_damage(tmp_path):
    weights = _create_dummy_weights(tmp_path)
    img_path = _create_raster_image(tmp_path / "clean.png", "PNG")
    fake_model = FakeYOLOModel([])

    backend = PretrainedCarDamageBackend(
        PretrainedCarDamageConfig(model_path=weights, confidence_threshold=0.25),
        model_loader=lambda _p: fake_model,
        device_resolver=lambda: "cpu",
    )
    direct = backend.analyze(img_path, source_ref="clean.png")
    assert direct.status == "no_damage_detected"
    assert direct.detected_damage is False
    assert direct.severity == "unknown"
    assert direct.confidence == 0.0
    assert direct.bounding_boxes == []
    assert "ne constitue pas une preuve d'absence de dommage" in direct.summary.lower()
    assert direct.extraction_metadata["no_detection_is_not_proof_of_no_damage"] is True

    # À travers ImageAnalysisAgent (seuil 0.5), confiance 0.0 -> classé uncertain avec avertissement
    via_agent = ImageAnalysisAgent(backend=backend).analyze(img_path, source_ref="clean.png")
    assert via_agent.status == "uncertain"
    assert via_agent.detected_damage is False
    assert via_agent.severity == "unknown"
    assert len(via_agent.warnings) >= 2


def test_low_confidence_detection_downgraded_to_uncertain(tmp_path):
    weights = _create_dummy_weights(tmp_path)
    img_path = _create_raster_image(tmp_path / "dim.jpg", "JPEG")
    fake_model = FakeYOLOModel([([20.0, 20.0, 80.0, 80.0], 0.36, 2)])  # crack

    backend = PretrainedCarDamageBackend(
        PretrainedCarDamageConfig(model_path=weights, confidence_threshold=0.25),
        model_loader=lambda _p: fake_model,
        device_resolver=lambda: "cpu",
    )
    agent = ImageAnalysisAgent(
        backend=backend,
        config=ImageAnalysisConfig(low_confidence_threshold=0.5),
    )
    out = agent.analyze(img_path, source_ref="dim.jpg")

    assert out.status == "uncertain"
    assert out.detected_damage is True
    assert out.severity == "unknown"
    assert out.vehicle_zone == "zone non identifiee"
    assert out.confidence == pytest.approx(0.36)
    assert len(out.bounding_boxes) == 1
    assert any("inférieure au seuil" in w for w in out.warnings)


def test_corrupt_and_unsupported_images_fail_honestly(tmp_path):
    weights = _create_dummy_weights(tmp_path)
    load_count = 0

    def counting_loader(_p: Path) -> FakeYOLOModel:
        nonlocal load_count
        load_count += 1
        return FakeYOLOModel([])

    backend = PretrainedCarDamageBackend(
        PretrainedCarDamageConfig(model_path=weights),
        model_loader=counting_loader,
        device_resolver=lambda: "cpu",
    )
    agent = ImageAnalysisAgent(backend=backend)

    corrupt = tmp_path / "broken.jpg"
    corrupt.write_bytes(b"\xff\xd8\xff\xe0truncated-corrupt-bytes")
    corrupt_out = agent.analyze(corrupt, source_ref="broken.jpg")
    assert corrupt_out.status == "failed"
    assert corrupt_out.detected_damage is None
    assert corrupt_out.bounding_boxes == []
    assert corrupt_out.confidence == 0.0
    assert corrupt_out.extraction_metadata["error_code"] == "corrupt_image"
    # Le modèle ne doit pas être chargé pour une image déjà corrompue
    assert load_count == 0

    bmp = tmp_path / "legacy.bmp"
    Image.new("RGB", (50, 50)).save(bmp, format="BMP")
    unsupported_out = agent.analyze(bmp, source_ref="legacy.bmp")
    assert unsupported_out.status == "unsupported"
    assert unsupported_out.detected_damage is None
    assert unsupported_out.bounding_boxes == []
    assert load_count == 0


def test_missing_weights_and_model_initialization_failure(tmp_path):
    img_path = _create_raster_image(tmp_path / "car.png", "PNG")

    # 1. Poids absents
    missing_backend = PretrainedCarDamageBackend(
        PretrainedCarDamageConfig(model_path=tmp_path / "nonexistent.pt"),
        device_resolver=lambda: "cpu",
    )
    missing_out = ImageAnalysisAgent(backend=missing_backend).analyze(img_path, source_ref="car.png")
    assert missing_out.status == "failed"
    assert missing_out.detected_damage is None
    assert missing_out.bounding_boxes == []
    assert missing_out.extraction_metadata["error_code"] == "missing_model_weights"
    assert missing_out.error_message is not None

    # 2. Échec d'initialisation du modèle
    weights = _create_dummy_weights(tmp_path)

    def broken_loader(_p: Path) -> Any:
        raise RuntimeError("corrupted checkpoint header")

    init_fail_backend = PretrainedCarDamageBackend(
        PretrainedCarDamageConfig(model_path=weights),
        model_loader=broken_loader,
        device_resolver=lambda: "cpu",
    )
    init_fail_out = ImageAnalysisAgent(backend=init_fail_backend).analyze(
        img_path, source_ref="car.png"
    )
    assert init_fail_out.status == "failed"
    assert init_fail_out.detected_damage is None
    assert init_fail_out.bounding_boxes == []
    assert init_fail_out.extraction_metadata["error_code"] == "model_init_failed"
    assert "corrupted checkpoint header" in (init_fail_out.error_message or "")


def test_lazy_loading_and_model_reuse_across_images(tmp_path):
    clear_pretrained_model_cache()
    weights = _create_dummy_weights(tmp_path)
    load_calls: list[Path] = []
    fake_model = FakeYOLOModel([([5.0, 5.0, 50.0, 50.0], 0.80, 0)])

    def tracking_loader(path: Path) -> FakeYOLOModel:
        load_calls.append(path)
        return fake_model

    backend = PretrainedCarDamageBackend(
        PretrainedCarDamageConfig(model_path=weights),
        model_loader=tracking_loader,
        device_resolver=lambda: "cpu",
    )
    # Chargement paresseux : aucun chargement à l'instanciation
    assert load_calls == []

    for idx in range(3):
        p = _create_raster_image(tmp_path / f"img_{idx}.jpg", "JPEG")
        out = backend.analyze(p, source_ref=f"img_{idx}.jpg")
        assert out.status == "analyzed"

    # Le modèle a été chargé UNE SEULE FOIS et réutilisé pour les 3 images
    assert len(load_calls) == 1
    assert len(fake_model.predict_calls) == 3


def test_pretrained_output_compatible_with_evidence_adapter(tmp_path):
    weights = _create_dummy_weights(tmp_path)
    img_path = _create_raster_image(tmp_path / "rear_bumper.webp", "WEBP", size=(640, 480))
    fake_model = FakeYOLOModel(
        [
            ([100.0, 120.0, 340.0, 290.0], 0.88, 0),  # dent
            ([350.0, 140.0, 490.0, 210.0], 0.72, 1),  # scratch
        ]
    )
    backend = PretrainedCarDamageBackend(
        PretrainedCarDamageConfig(model_path=weights),
        model_loader=lambda _p: fake_model,
        device_resolver=lambda: "cpu",
    )
    out = ImageAnalysisAgent(backend=backend).analyze(img_path, source_ref="rear_bumper.webp")

    adapter = EvidenceAdapter()
    merged = adapter.merge_into_store(_base_store(), image_outputs=[out])

    by_id = {ev.evidence_id: ev for ev in merged.evidences}
    assert "ev-image-rear-bumper" in by_id
    ev = by_id["ev-image-rear-bumper"]
    assert ev.source_type == "image"
    assert ev.attributes["damage_detected"] is True
    assert ev.attributes["damage_type"] == "dent, scratch"
    assert ev.attributes["severity"] == "unknown"
    assert ev.attributes["zone"] == "zone non identifiee"
    assert ev.attributes["is_synthetic_fixture"] is False
    assert ev.attributes["model_name"] == DEFAULT_MODEL_REPO_ID
    assert ev.attributes["model_version"] == DEFAULT_MODEL_REVISION
    assert len(ev.attributes["bounding_boxes"]) == 2
    assert merged.consistency.status == "consistent"
    assert merged.fraud.score == 0.0


def test_pretrained_backend_has_no_coupling_to_reasoning_or_decisions():
    import vericlaim.agents.image_analysis.pretrained_backend as mod

    text = Path(mod.__file__).read_text(encoding="utf-8")
    for forbidden in (
        "agents.generator",
        "agents.reflection",
        "vericlaim.orchestration",
        "vericlaim.validation",
        "vericlaim.coverage",
        "vericlaim.fraud",
        "vericlaim.decision",
        "vericlaim.policy",
    ):
        assert forbidden not in text
