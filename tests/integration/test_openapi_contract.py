import json
from pathlib import Path

from fastapi.testclient import TestClient

from backend.api.main import app


client = TestClient(app)
PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _registered_paths(routes) -> list[str]:
    paths: list[str] = []
    for route in routes:
        included = getattr(route, "original_router", None)
        if included is not None:
            paths.extend(_registered_paths(included.routes))
        elif path := getattr(route, "path", None):
            paths.append(path)
    return paths


def test_health_endpoint_is_operational() -> None:
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "vericlaim-api",
        "api_version": "v1",
    }


def test_openapi_contains_frontend_integration_paths() -> None:
    paths = app.openapi()["paths"]

    expected_paths = {
        "/api/v1/claims",
        "/api/v1/claims/{claim_id}/attachments",
        "/api/v1/claims/{claim_id}/artifacts",
        "/api/v1/claims/{claim_id}/process",
        "/api/v1/claims/{claim_id}/status",
        "/api/v1/claims/{claim_id}/evidence",
        "/api/v1/claims/{claim_id}/events",
        "/api/v1/claims/{claim_id}/relations",
        "/api/v1/claims/{claim_id}/decision",
        "/api/v1/reviews",
        "/api/v1/reviews/{claim_id}/decision",
        "/api/v1/reviews/{claim_id}/request-documents",
        "/api/v1/attachments/allowed",
        "/api/v1/claims/{claim_id}/fraud-signals",
        "/api/v1/claims/{claim_id}/fraud-assessment",
        "/api/v1/claims/{claim_id}/clauses",
        "/api/v1/claims/{claim_id}/letter",
        "/api/v1/claims/{claim_id}/history",
        "/api/v1/evaluation/metrics",
        "/api/v1/reviews/pending",
        "/api/v1/reviews/history",
        "/api/v1/multimodal/capabilities",
        "/api/v1/multimodal/analyze/{agent_name}",
        "/api/v1/multimodal/measurements",
    }

    assert expected_paths <= set(paths)
    route_paths = _registered_paths(app.routes)
    for path in {
        "/api/v1/multimodal/capabilities",
        "/api/v1/multimodal/analyze/{agent_name}",
        "/api/v1/multimodal/measurements",
    }:
        assert route_paths.count(path) == 1


def test_evaluation_endpoint_reports_measured_official_cases() -> None:
    response = client.get("/api/v1/evaluation/metrics")

    assert response.status_code == 200
    assert response.json()["sample_size"] == 4
    assert response.json()["decision_accuracy"] == 1.0


def test_exported_openapi_matches_runtime_schema() -> None:
    exported = json.loads(
        (PROJECT_ROOT / "docs" / "openapi.json").read_text(encoding="utf-8")
    )

    assert exported == app.openapi()
