"""Central configuration loaded from environment variables and `.env`."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Application settings supporting FreeLLMAPI, direct LiteLLM providers, and offline mode."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    llm_api_base: str = Field(default="", alias="LLM_API_BASE")
    llm_api_key: str = Field(default="", alias="LLM_API_KEY")
    llm_model: str = Field(default="gemini/gemini-2.5-flash", alias="LLM_MODEL")
    vision_model: str = Field(default="", alias="VISION_MODEL")
    audio_model: str = Field(default="auto", alias="AUDIO_MODEL")
    embedding_model: str = Field(default="auto", alias="EMBEDDING_MODEL")
    freellmapi_url: str = Field(default="http://127.0.0.1:3001", alias="FREELLMAPI_URL")
    offline_mode: bool = Field(default=False, alias="VERICLAIM_OFFLINE_MODE")

    # Local ONNX computer-vision settings
    vision_local_enabled: bool = Field(default=True, alias="VERICLAIM_LOCAL_VISION")
    vision_backend: Literal["auto", "yolo_seg", "yolo_det", "off"] = Field(
        default="auto", alias="VERICLAIM_VISION_BACKEND"
    )
    vision_verify_sha256: bool = Field(default=True, alias="VERICLAIM_VISION_VERIFY_SHA256")
    phash_hamming_threshold: int = Field(
        default=6, ge=0, le=32, alias="VERICLAIM_PHASH_HAMMING_THRESHOLD"
    )

    llm_timeout_seconds: float = 25.0
    max_arbitrator_retries: int = 2
    fraud_review_threshold: float = 0.55

    # Optional external integrations
    supabase_url: str = Field(default="", alias="SUPABASE_URL")
    supabase_anon_key: str = Field(default="", alias="SUPABASE_ANON_KEY")
    langfuse_public_key: str = Field(default="", alias="LANGFUSE_PUBLIC_KEY")
    langfuse_secret_key: str = Field(default="", alias="LANGFUSE_SECRET_KEY")
    langfuse_host: str = Field(default="", alias="LANGFUSE_HOST")

    # Project paths
    project_root: Path = PROJECT_ROOT
    schema_path: Path = PROJECT_ROOT / "contracts" / "evidence-store.schema.json"
    default_contract_path: Path = (
        PROJECT_ROOT / "data" / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md"
    )
    sample_claim_path: Path = PROJECT_ROOT / "data" / "sample-claim" / "claim.json"
    synthetic_dir: Path = PROJECT_ROOT / "data" / "synthetic-dataset"
    results_dir: Path = PROJECT_ROOT / "results"
    sqlite_path: Path = PROJECT_ROOT / "results" / "vericlaim.sqlite3"
    telemetry_path: Path = PROJECT_ROOT / "results" / "telemetry.jsonl"
    vision_model_dir: Path = PROJECT_ROOT / "models" / "yolo11s_seg"
    vision_det_fallback_dir: Path = (
        PROJECT_ROOT / "artifacts" / "training_review" / "exported_model"
    )
    vision_thresholds_path: Path = (
        PROJECT_ROOT / "models" / "yolo11s_seg" / "vision_thresholds.json"
    )
    vehide_dataset_dir: Path = PROJECT_ROOT / "entrainement de model" / "data" / "VehiDE"
    negative_controls_dir: Path = (
        PROJECT_ROOT / "entrainement de model" / "data" / "negative_controls"
    )

    @property
    def effective_api_base(self) -> str | None:
        """Return normalized OpenAI-compatible base URL when configured."""
        cleaned = self.llm_api_base.strip().rstrip("/")
        return cleaned or None

    @property
    def effective_vision_model(self) -> str:
        """Return explicit vision model or fall back to primary multimodal LLM model."""
        return self.vision_model.strip() or self.llm_model

    @property
    def is_freellmapi_gateway(self) -> bool:
        """Whether LLM_API_BASE targets a local/custom OpenAI-compatible gateway like FreeLLMAPI."""
        base = self.effective_api_base or ""
        return bool(base)

    @property
    def use_online_llm(self) -> bool:
        """Whether online LiteLLM calls are enabled and configured."""
        if self.offline_mode:
            return False
        return bool(self.llm_api_key.strip() or self.effective_api_base)

    def resolve_vision_model_dir(self) -> Path | None:
        """Resolve active local ONNX bundle directory according to vision_backend setting."""
        if not self.vision_local_enabled or self.vision_backend == "off":
            return None
        if self.vision_backend == "yolo_det":
            return (
                self.vision_det_fallback_dir
                if (self.vision_det_fallback_dir / "model.onnx").exists()
                else None
            )
        if self.vision_backend == "yolo_seg":
            return (
                self.vision_model_dir if (self.vision_model_dir / "model.onnx").exists() else None
            )
        # auto: prefer primary YOLO11s-seg, fall back to YOLO11s-det if seg bundle unavailable
        if (self.vision_model_dir / "model.onnx").exists():
            return self.vision_model_dir
        if (self.vision_det_fallback_dir / "model.onnx").exists():
            return self.vision_det_fallback_dir
        return None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached singleton settings instance."""
    return Settings()
