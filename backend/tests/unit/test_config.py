from app.core.config import Settings
from pydantic import ValidationError
import pytest


def test_settings_defaults_and_validation() -> None:
    settings = Settings()
    assert settings.vision_service_url == "http://vision-service:8001"
    assert settings.http_timeout == 10
    assert settings.svg_render_timeout_seconds == 10

    configured = Settings(vision_service_url="http://vision:8001", http_timeout=2.5)
    assert configured.vision_service_url == "http://vision:8001"
    assert configured.http_timeout == 2.5


@pytest.mark.parametrize("timeout", [0, -1, 30.1, float("inf"), float("nan")])
def test_svg_render_timeout_rejects_unreasonable_limits(timeout: float) -> None:
    with pytest.raises(ValidationError):
        Settings(svg_render_timeout_seconds=timeout)


def test_svg_render_timeout_accepts_configured_limit() -> None:
    settings = Settings(svg_render_timeout_seconds=12.5)
    assert settings.svg_render_timeout_seconds == 12.5


def test_settings_load_environment_variables(monkeypatch) -> None:
    monkeypatch.setenv("VISION_SERVICE_URL", "http://configured-vision:8001")
    monkeypatch.setenv("HTTP_TIMEOUT", "4.5")
    settings = Settings(_env_file=None)
    assert settings.vision_service_url == "http://configured-vision:8001"
    assert settings.http_timeout == 4.5

    monkeypatch.setenv("SVG_RENDER_TIMEOUT_SECONDS", "7")
    settings = Settings(_env_file=None)
    assert settings.svg_render_timeout_seconds == 7
