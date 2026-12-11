from io import BytesIO
from types import SimpleNamespace

from fastapi.testclient import TestClient
from PIL import Image
import pytest
import torch

from app.api.predict import InvalidImageError, decode_image
from app.core.config import Settings
from app.inference.engine import InferenceBusyError, InferenceEngine, ModelLoadError, load_inference_engine
from app.main import app
from app.schemas.prediction import DamageClass, Detection, PredictionResponse


def _image_bytes(image_format: str = "PNG", size: tuple[int, int] = (24, 18)) -> bytes:
    image = Image.new("RGB", size, color=(255, 255, 255))
    output = BytesIO()
    image.save(output, format=image_format)
    return output.getvalue()


@pytest.mark.parametrize("image_format", ["PNG", "JPEG"])
def test_decode_image_accepts_supported_formats(image_format: str) -> None:
    image = decode_image(_image_bytes(image_format), max_pixels=1000)
    assert image.mode == "RGB"
    assert image.size == (24, 18)


def test_decode_image_rejects_unsupported_corrupt_and_oversized_inputs() -> None:
    with pytest.raises(InvalidImageError, match="unsupported_image_format"):
        decode_image(_image_bytes("GIF"), max_pixels=1000)
    with pytest.raises(InvalidImageError, match="invalid_image"):
        decode_image(b"not an image", max_pixels=1000)
    with pytest.raises(InvalidImageError, match="image_dimensions_exceeded"):
        decode_image(_image_bytes(size=(40, 40)), max_pixels=1000)


def test_model_load_fails_closed_for_missing_or_wrong_checkpoint(tmp_path) -> None:
    with pytest.raises(ModelLoadError, match="model_missing"):
        load_inference_engine(Settings(model_path=str(tmp_path / "missing.pt")))
    checkpoint = tmp_path / "wrong.pt"
    checkpoint.write_bytes(b"not the pinned model")
    with pytest.raises(ModelLoadError, match="model_checksum_mismatch"):
        load_inference_engine(Settings(model_path=str(checkpoint)))


def test_prediction_schema_checks_class_and_box_bounds() -> None:
    detection = Detection(
        class_id=1,
        class_name=DamageClass.DENT,
        confidence=0.8,
        bbox_xyxy=[1, 2, 10, 11],
    )
    response = PredictionResponse(
        status="success",
        model_version="vericlaim-v6",
        image_width=12,
        image_height=12,
        inference_ms=2.0,
        detections=[detection],
    )
    assert response.detections[0].bbox_xyxy == (1, 2, 10, 11)
    with pytest.raises(ValueError, match="does not match"):
        Detection(class_id=0, class_name=DamageClass.DENT, confidence=0.8, bbox_xyxy=[1, 2, 10, 11])
    with pytest.raises(ValueError, match="exceeds image"):
        PredictionResponse(
            status="success",
            model_version="vericlaim-v6",
            image_width=8,
            image_height=8,
            inference_ms=2.0,
            detections=[detection],
        )


class _FakeBoxes:
    xyxy = torch.tensor([[1.0, 2.0, 10.0, 11.0]])
    conf = torch.tensor([0.75])
    cls = torch.tensor([1.0])


class _FakeModel:
    def __init__(self, boxes: object) -> None:
        self.boxes = boxes
        self.kwargs: dict[str, object] = {}

    def predict(self, _image: Image.Image, **kwargs: object) -> list[object]:
        self.kwargs = kwargs
        return [SimpleNamespace(boxes=self.boxes)]


def test_engine_runs_bounded_cpu_inference_and_allows_empty_detections() -> None:
    settings = Settings(max_concurrent_inferences=1)
    fake_model = _FakeModel(_FakeBoxes())
    engine = InferenceEngine(fake_model, settings)
    image = Image.new("RGB", (20, 20))
    result = engine.predict(image)
    assert result.status == "success"
    assert result.detections[0].class_name == DamageClass.DENT
    assert result.detections[0].bbox_xyxy == (1.0, 2.0, 10.0, 11.0)
    assert fake_model.kwargs["device"] == "cpu"
    assert fake_model.kwargs["imgsz"] == 640
    assert fake_model.kwargs["conf"] == 0.2
    assert fake_model.kwargs["iou"] == 0.5

    empty_result = InferenceEngine(_FakeModel(None), settings).predict(image)
    assert empty_result.status == "success"
    assert empty_result.detections == []


def test_prediction_route_rejects_when_model_is_not_ready() -> None:
    with TestClient(app) as client:
        response = client.post("/api/v1/predict", files={"file": ("x.png", _image_bytes(), "image/png")})
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "model_not_ready"


def test_prediction_route_returns_validated_cpu_result(monkeypatch) -> None:
    from app.api import predict as predict_module

    class FakeEngine(InferenceEngine):
        def predict(self, image: Image.Image) -> PredictionResponse:
            return PredictionResponse(
                status="success",
                model_version="vericlaim-v6",
                image_width=image.width,
                image_height=image.height,
                inference_ms=1.0,
                detections=[],
            )

    monkeypatch.setattr(predict_module, "InferenceEngine", FakeEngine)
    with TestClient(app) as client:
        app.state.inference_engine = FakeEngine(_FakeModel(None), Settings())
        response = client.post("/api/v1/predict", files={"file": ("car.png", _image_bytes(), "image/png")})
    assert response.status_code == 200
    assert response.json()["status"] == "success"
    assert response.json()["detections"] == []


def test_prediction_route_enforces_upload_limit(monkeypatch) -> None:
    from app.api import predict as predict_module

    class FakeEngine(InferenceEngine):
        def predict(self, image: Image.Image) -> PredictionResponse:
            raise AssertionError("oversized uploads must not reach inference")

    monkeypatch.setattr(predict_module, "InferenceEngine", FakeEngine)
    monkeypatch.setattr(predict_module, "get_settings", lambda: Settings(max_upload_bytes=1024))
    with TestClient(app) as client:
        app.state.inference_engine = FakeEngine(_FakeModel(None), Settings())
        response = client.post("/api/v1/predict", files={"file": ("large.png", b"x" * 1025, "image/png")})
    assert response.status_code == 413
    assert response.json()["detail"]["code"] == "image_too_large"


def test_busy_error_is_explicit() -> None:
    assert issubclass(InferenceBusyError, RuntimeError)
