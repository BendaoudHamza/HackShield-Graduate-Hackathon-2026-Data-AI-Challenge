"""Environment-only OpenAI configuration.

The secret uses ``SecretStr`` so normal representations and validation errors
cannot reveal it. Application code must never log ``model_dump()`` for this
settings object.
"""

from pydantic import AliasChoices, Field, HttpUrl, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class OpenAISettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    api_key: SecretStr | None = Field(default=None, validation_alias="OPENAI_API_KEY")
    ai_enabled: bool = Field(default=False, validation_alias="DEEPVISION_AI_ENABLED")
    base_url: HttpUrl = Field(
        default="https://api.openai.com/v1",
        validation_alias="OPENAI_BASE_URL",
    )
    model_fast: str = Field(default="gpt-6-luna", validation_alias="OPENAI_MODEL_FAST")
    model_balanced: str = Field(default="gpt-6.2-sol", validation_alias="OPENAI_MODEL_BALANCED")
    model_vision: str = Field(default="gpt-6.1-terra", validation_alias="OPENAI_MODEL_VISION")
    model_complex: str = Field(default="gpt-6.2-astra", validation_alias="OPENAI_MODEL_COMPLEX")
    embedding_model: str = Field(default="text-embedding-3-small", validation_alias="OPENAI_EMBEDDING_MODEL")
    # OPENAI_MODEL_AUDIO is the canonical name (shared with the multimodal audio agent);
    # OPENAI_TRANSCRIPTION_MODEL stays accepted for backward compatibility.
    transcription_model: str = Field(default="gpt-transcribe", validation_alias=AliasChoices("OPENAI_MODEL_AUDIO", "OPENAI_TRANSCRIPTION_MODEL"))
    diarization_model: str = Field(default="gpt-4o-transcribe-diarize", validation_alias="OPENAI_DIARIZATION_MODEL")
    moderation_model: str = Field(default="omni-moderation-latest", validation_alias="OPENAI_MODERATION_MODEL")
    timeout_seconds: float = Field(default=30.0, gt=0, le=120, validation_alias="OPENAI_TIMEOUT_SECONDS")
    max_retries: int = Field(default=2, ge=0, le=3, validation_alias="OPENAI_MAX_RETRIES")
    max_output_tokens: int = Field(default=1200, ge=16, le=8192, validation_alias="OPENAI_MAX_OUTPUT_TOKENS")
    max_estimated_cost_usd: float = Field(default=0.05, gt=0, le=5, validation_alias="OPENAI_MAX_ESTIMATED_COST_USD")

    @field_validator("base_url")
    @classmethod
    def require_official_v1_endpoint(cls, value: HttpUrl) -> HttpUrl:
        normalized = str(value).rstrip("/")
        if normalized != "https://api.openai.com/v1":
            raise ValueError("OPENAI_BASE_URL must be https://api.openai.com/v1")
        return value

    def require_api_key(self) -> str:
        if self.api_key is None or not self.api_key.get_secret_value().strip():
            raise RuntimeError("OPENAI_API_KEY is not configured")
        return self.api_key.get_secret_value()
