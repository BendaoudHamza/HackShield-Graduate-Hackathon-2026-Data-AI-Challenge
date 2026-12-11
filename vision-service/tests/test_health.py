from fastapi.testclient import TestClient

from app.api.health import health_payload
from app.core.config import Settings
from app.main import app


def test_health_without_model_weights(monkeypatch, tmp_path) -> None:
    model_path = tmp_path / "best.pt"
    monkeypatch.setattr("app.api.health.get_settings", lambda: Settings(model_path=str(model_path)))
    with TestClient(app) as client:
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json() == {
            "service": "vision-service",
            "status": "healthy",
            "model_loaded": False,
            "model_available": False,
            "version": "0.1.0",
        }
        assert client.get("/ready").status_code == 503


def test_model_availability_reflects_file(monkeypatch, tmp_path) -> None:
    model_path = tmp_path / "best.pt"
    model_path.write_bytes(b"placeholder")
    monkeypatch.setattr("app.api.health.get_settings", lambda: Settings(model_path=str(model_path)))
    assert health_payload()["model_available"] is True
    assert health_payload()["model_loaded"] is False


def test_readiness_uses_loaded_engine_not_file_presence(monkeypatch, tmp_path) -> None:
    model_path = tmp_path / "best.pt"
    model_path.write_bytes(b"placeholder")
    monkeypatch.setattr("app.api.health.get_settings", lambda: Settings(model_path=str(model_path)))
    with TestClient(app) as client:
        app.state.inference_engine = object()
        response = client.get("/ready")
        assert response.status_code == 200
        assert response.json()["status"] == "ready"
        assert response.json()["model_loaded"] is True
