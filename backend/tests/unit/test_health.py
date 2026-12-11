from fastapi.testclient import TestClient

from app.main import app


def test_backend_health_endpoint() -> None:
    response = TestClient(app).get("/health")
    assert response.status_code == 200
    assert response.json() == {
        "service": "backend",
        "status": "healthy",
        "version": "0.1.0",
    }
