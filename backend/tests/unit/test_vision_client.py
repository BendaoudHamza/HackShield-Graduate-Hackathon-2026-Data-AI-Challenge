from unittest.mock import AsyncMock

import httpx
import pytest
from pydantic import ValidationError
from fastapi.testclient import TestClient

from app.clients.vision_client import VisionServiceClient
from app.core.config import Settings
from app.processing.attachment_preparation import PreparedContent
from app.main import app


def test_vision_health_reports_degraded_when_unavailable(monkeypatch) -> None:
    monkeypatch.setattr(
        VisionServiceClient,
        "get_health",
        AsyncMock(return_value={"available": False, "status": "unavailable", "error": "offline"}),
    )
    response = TestClient(app).get("/health/vision")
    assert response.status_code == 200
    assert response.json()["status"] == "degraded"
    assert response.json()["vision_service"]["available"] is False


@pytest.mark.asyncio
async def test_vision_client_handles_http_errors(monkeypatch) -> None:
    import app.clients.vision_client as vision_client_module

    class OfflineClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def get(self, _url):
            raise httpx.ConnectError("offline")

    monkeypatch.setattr(vision_client_module, "get_settings", lambda: Settings())
    monkeypatch.setattr(vision_client_module.httpx, "AsyncClient", lambda **_kwargs: OfflineClient())
    result = await VisionServiceClient().get_health()
    assert result["available"] is False
    assert result["status"] == "unavailable"


@pytest.mark.asyncio
async def test_vision_client_validates_prediction_response(monkeypatch) -> None:
    import app.clients.vision_client as vision_client_module

    class Response:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return {
                "status": "success",
                "model_version": "vericlaim-v6",
                "image_width": 100,
                "image_height": 80,
                "inference_ms": 2.0,
                "detections": [],
            }

    class OnlineClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, url, files):
            assert url.endswith("/api/v1/predict")
            assert files["file"][2] == "image/png"
            return Response()

    monkeypatch.setattr(vision_client_module, "get_settings", lambda: Settings())
    monkeypatch.setattr(vision_client_module.httpx, "AsyncClient", lambda **_kwargs: OnlineClient())
    prepared = PreparedContent(
        source_ref="claim/photo.png",
        source_format="png",
        source_mime_type="image/png",
        prepared_format="png",
        prepared_mime_type="image/png",
        data=b"png",
    )
    result = await VisionServiceClient().predict(prepared)
    assert result.model_version == "vericlaim-v6"
    assert result.detections == []


@pytest.mark.asyncio
async def test_vision_client_sanitizes_unavailable_and_invalid_response(monkeypatch) -> None:
    import app.clients.vision_client as vision_client_module

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {"status": "success", "detections": [{"class_id": 999}]}

    class BadClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, *_args, **_kwargs):
            return Response()

    monkeypatch.setattr(vision_client_module, "get_settings", lambda: Settings())
    monkeypatch.setattr(vision_client_module.httpx, "AsyncClient", lambda **_kwargs: BadClient())
    prepared = PreparedContent(
        source_ref="claim/photo.png",
        source_format="png",
        source_mime_type="image/png",
        prepared_format="png",
        prepared_mime_type="image/png",
        data=b"png",
    )
    with pytest.raises(vision_client_module.VisionClientError, match="failed validation"):
        await VisionServiceClient().predict(prepared)


def test_vision_prediction_rejects_non_finite_and_out_of_bounds_fields() -> None:
    from app.schemas.vision import VisionPrediction

    base = {
        "status": "success",
        "model_version": "vericlaim-v6",
        "image_width": 100,
        "image_height": 80,
        "inference_ms": 2.0,
        "detections": [],
    }
    assert VisionPrediction.model_validate(base).detections == []
    missing_status = dict(base)
    missing_status.pop("status")
    with pytest.raises(ValidationError):
        VisionPrediction.model_validate(missing_status)

    invalid_confidence = {
        **base,
        "detections": [
            {"class_id": 1, "class_name": "dent", "confidence": float("nan"), "bbox_xyxy": [1, 2, 10, 11]}
        ],
    }
    with pytest.raises(ValidationError):
        VisionPrediction.model_validate(invalid_confidence)

    invalid_bounds = {
        **base,
        "detections": [
            {"class_id": 1, "class_name": "dent", "confidence": 0.8, "bbox_xyxy": [1, 2, 101, 11]}
        ],
    }
    with pytest.raises(ValidationError):
        VisionPrediction.model_validate(invalid_bounds)
