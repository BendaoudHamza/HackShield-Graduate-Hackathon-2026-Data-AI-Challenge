"""Application settings loaded from environment variables and the repository-root ``.env`` file.

All filesystem paths are resolved against the repository root, so the backend behaves the
same whether it is started from the repository root, from ``backend/`` or from the tests.
Secrets are stored as :class:`pydantic.SecretStr` so they never appear in ``repr`` or logs.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

#: Absolute path of the repository root (``backend/vericlaim/config.py`` -> two levels up).
REPO_ROOT: Path = Path(__file__).resolve().parents[2]

#: Location of the local, never-committed environment file.
ENV_FILE: Path = REPO_ROOT / ".env"


class Settings(BaseSettings):
    """Typed runtime configuration of the VeriClaim backend.

    Values are read, in order of precedence, from process environment variables, then from
    the repository-root ``.env`` file, then from the defaults below. Variable names are the
    upper-case field names (for example ``LLM_API_KEY``).
    """

    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- LLM (LiteLLM -> OpenRouter) -------------------------------------------------------
    llm_enabled: bool = Field(
        default=True,
        description="Master switch. When false, every agent uses its deterministic fallback.",
    )
    llm_api_key: SecretStr | None = Field(
        default=None, description="OpenRouter API key. Never logged nor returned by the API."
    )
    llm_model: str = Field(
        default="openrouter/openai/gpt-4o-mini",
        description="LiteLLM model identifier (``openrouter/<provider>/<model>``).",
    )
    llm_base_url: str = Field(
        default="https://openrouter.ai/api/v1", description="OpenAI-compatible base URL."
    )
    llm_timeout_s: float = Field(default=30.0, gt=0, description="Per-call timeout in seconds.")
    llm_max_retries: int = Field(default=2, ge=0, le=5, description="Retries per LLM call.")

    # --- Data and artefact paths (relative paths are resolved against REPO_ROOT) -----------
    data_dir: Path = Field(default=Path("data"), description="Root of the claim datasets.")
    contract_path: Path = Field(
        default=Path("data/synthetic-dataset/contracts/auto-policy-synthetic.md"),
        description="Insurance contract indexed by the RAG module.",
    )
    schema_path: Path = Field(
        default=Path("contracts/evidence-store.schema.json"),
        description="JSON Schema of the EvidenceStore exchanged between agents.",
    )
    db_path: Path = Field(
        default=Path("var/vericlaim.db"), description="SQLite database (created on demand)."
    )
    yolo_weights_path: Path = Field(
        default=Path("models/vehide-yolov8-seg.pt"),
        description="YOLOv8-seg VehiDE weights (optional: image agent degrades without them).",
    )

    # --- RAG -----------------------------------------------------------------------------
    rag_use_dense: bool = Field(
        default=False,
        description=(
            "Use bge embeddings + reranker when the 'ml' extra is installed. Off by default: "
            "the reported numbers are BM25-only and the hybrid mode is not evaluated."
        ),
    )
    rag_dense_model: str = Field(
        default="BAAI/bge-small-en-v1.5", description="Sentence-transformers bi-encoder."
    )
    rag_reranker_model: str = Field(
        default="BAAI/bge-reranker-base", description="Sentence-transformers cross-encoder."
    )

    # --- API -----------------------------------------------------------------------------
    cors_origins: str = Field(
        default="http://localhost:5173,http://127.0.0.1:5173",
        description="Comma-separated list of origins allowed to call the API (Vite dev server).",
    )

    @field_validator("data_dir", "contract_path", "schema_path", "db_path", "yolo_weights_path")
    @classmethod
    def _resolve_against_repo_root(cls, value: Path) -> Path:
        """Turn a relative path into an absolute path anchored at the repository root."""
        path = Path(value).expanduser()
        return path if path.is_absolute() else (REPO_ROOT / path).resolve()

    @property
    def cors_origin_list(self) -> list[str]:
        """Return ``cors_origins`` as a clean list (empty entries removed)."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def llm_configured(self) -> bool:
        """True when the LLM is enabled *and* an API key is present."""
        has_key = self.llm_api_key is not None and bool(self.llm_api_key.get_secret_value())
        return self.llm_enabled and has_key


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide :class:`Settings` instance (cached after the first call)."""
    return Settings()
