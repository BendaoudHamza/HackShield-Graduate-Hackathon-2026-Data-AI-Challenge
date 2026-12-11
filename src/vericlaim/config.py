"""Runtime configuration, loaded from environment variables and a local .env file."""

from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Settings for one deployment of the pipeline.

    Every field maps to an upper-case environment variable of the same name
    (``LLM_API_KEY``, ``VAR_DIR``, ...). Missing values fall back to safe local
    defaults; an empty API key simply disables the language-model path.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    llm_api_key: str = ""
    llm_model: str = ""
    llm_provider: str = ""
    llm_base_url: str = ""
    llm_extra_headers: str = ""
    llm_query: str = ""
    llm_session_id: str = ""
    llm_timeout_s: float = 60.0

    image_detect_timeout_s: float = 20.0
    image_detect_confidence: float = 0.15
    image_model_path: str = ""
    audio_model: str = "base"
    audio_timeout_s: float = 180.0

    var_dir: Path = Path("var")

    @property
    def llm_enabled(self) -> bool:
        """Whether a language-model provider is configured."""
        return bool(self.llm_api_key and self.llm_model)


def load_settings() -> Settings:
    """Load settings from the environment; safe to call repeatedly."""
    return Settings()
