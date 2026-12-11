from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


_PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(_PROJECT_ROOT / ".env", ".env"), env_file_encoding="utf-8", extra="ignore",
    )

    app_name: str = "VeriClaim"
    app_env: str = "development"
    log_level: str = "INFO"
    vision_service_url: str = "http://vision-service:8001"
    http_timeout: float = Field(default=10.0, gt=0)
    vision_timeout_seconds: float = Field(default=30.0, gt=0, le=120)
    gemini_api_key: SecretStr | None = None
    gemini_model: str | None = None
    gemini_timeout_seconds: float = Field(default=30.0, gt=0, le=120)
    gemini_max_retries: int = Field(default=1, ge=0, le=1)
    svg_render_timeout_seconds: float = Field(default=10.0, gt=0, le=30, allow_inf_nan=False)

    data_dir: Path = _PROJECT_ROOT / "data"
    contracts_dir: Path = _PROJECT_ROOT / "contracts"
    upload_dir: Path | None = None
    groq_api_key: SecretStr = SecretStr("")
    groq_model: str = "openai/gpt-oss-20b"


@lru_cache
def get_settings() -> Settings:
    return Settings()
