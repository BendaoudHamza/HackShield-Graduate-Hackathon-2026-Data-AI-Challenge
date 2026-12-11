"""The API entry point: the health endpoint answers, and unknown paths use the framework's 404."""

from __future__ import annotations

from fastapi.testclient import TestClient

from main import app

client = TestClient(app)


def test_health_reports_status_and_version() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "vericlaim-backend",
        "version": app.version,
    }


def test_unknown_path_is_a_404() -> None:
    assert client.get("/no-such-path").status_code == 404
