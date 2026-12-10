"""Smoke tests: config paths resolve to real files and ``/health`` works without leaking secrets."""

from __future__ import annotations

from fastapi.testclient import TestClient

from vericlaim.api.main import create_app
from vericlaim.config import REPO_ROOT, Settings

FAKE_KEY = "sk-or-test-THIS-MUST-NEVER-LEAK-1234"


def _isolated_settings(**overrides: object) -> Settings:
    """Build settings that ignore the developer's local ``.env`` file."""
    return Settings(_env_file=None, **overrides)  # type: ignore[call-arg]


def test_default_paths_exist() -> None:
    """Data directory, contract and EvidenceStore schema shipped with the repo are found."""
    settings = _isolated_settings()
    assert settings.data_dir.is_dir()
    assert settings.contract_path.is_file()
    assert settings.schema_path.is_file()


def test_relative_paths_are_resolved_against_repo_root() -> None:
    """Relative paths in the environment are anchored at the repository root."""
    settings = _isolated_settings(db_path="var/test.db")
    assert settings.db_path == (REPO_ROOT / "var" / "test.db").resolve()


def test_cors_origins_are_parsed() -> None:
    """The comma-separated CORS variable is split into a clean list."""
    settings = _isolated_settings(cors_origins=" http://a.test , ,http://b.test")
    assert settings.cors_origin_list == ["http://a.test", "http://b.test"]


def test_health_ok() -> None:
    """``GET /health`` answers 200 with status ok and the expected structure."""
    client = TestClient(create_app(_isolated_settings(llm_enabled=False)))
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["llm"] == {
        "enabled": False,
        "configured": False,
        "model": body["llm"]["model"],
    }
    assert set(body["resources"]) == {"data_dir", "contract", "schema", "yolo_weights"}


def test_health_never_exposes_the_api_key() -> None:
    """The API key is reported only as a boolean, never as a value."""
    settings = _isolated_settings(llm_enabled=True, llm_api_key=FAKE_KEY)
    client = TestClient(create_app(settings))
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["llm"]["configured"] is True
    assert FAKE_KEY not in response.text
    assert FAKE_KEY not in repr(settings)
