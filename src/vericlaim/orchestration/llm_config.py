"""Explicit opt-in LLM runtime configuration and dependency-injection factory (Yassir-owned).

Default execution mode is strictly ``"deterministic"`` (offline, zero network calls).
When ``mode="live"`` is explicitly requested, configuration is validated eagerly so missing
credentials or model identifiers fail clearly via ``LLMProviderError`` rather than silently
falling back to deterministic execution. Secrets are never exposed in logs, reprs, or errors.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator

from vericlaim.analysis.llm import (
    LLMBackend,
    LLMProviderError,
    OpenAICompatibleLLMBackend,
    load_env_file,
)

LLMExecutionMode = Literal["deterministic", "live"]
DEFAULT_LLM_BASE_URL = "https://api.openai.com/v1"


def _validate_base_url(url: str) -> str:
    cleaned = url.strip().rstrip("/")
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise LLMProviderError(
            "invalid_input",
            "Configuration LLM_BASE_URL invalide : une URL http(s) valide est requise.",
        )
    return cleaned


class LLMRuntimeConfig(BaseModel):
    """Explicit opt-in runtime configuration for LLM-backed Generator/Reflection execution.

    Credentials are stored as ``SecretStr`` so they are automatically masked in ``repr()``,
    logs, and Pydantic serialization.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    mode: LLMExecutionMode = "deterministic"
    model: str | None = None
    base_url: str = DEFAULT_LLM_BASE_URL
    api_key: SecretStr | None = None
    timeout_seconds: float = Field(default=30.0, gt=0.0, le=300.0)
    max_rate_limit_retries: int = Field(default=2, ge=0, le=10)
    generator_validation_retries: int = Field(default=0, ge=0, le=5)
    reflection_validation_retries: int = Field(default=0, ge=0, le=5)

    @model_validator(mode="after")
    def _validate_mode_requirements(self) -> "LLMRuntimeConfig":
        if self.mode == "live":
            missing: list[str] = []
            if not self.model or not self.model.strip():
                missing.append("LLM_MODEL")
            raw_key = self.api_key.get_secret_value() if self.api_key is not None else ""
            if not raw_key.strip():
                missing.append("LLM_API_KEY")
            if missing:
                raise LLMProviderError(
                    "invalid_input",
                    "Mode LLM 'live' explicitement demandé mais configuration incomplète : "
                    f"variable(s) manquante(s) {', '.join(missing)}. "
                    "Aucun repli silencieux vers le mode déterministe n'est autorisé.",
                )
            _validate_base_url(self.base_url)
        return self

    @classmethod
    def deterministic(cls) -> "LLMRuntimeConfig":
        """Return explicit deterministic offline configuration (default)."""
        return cls(mode="deterministic")

    @classmethod
    def from_env(
        cls,
        env_path: Path | str = ".env",
        *,
        mode: LLMExecutionMode = "live",
        timeout_seconds: float = 30.0,
        max_rate_limit_retries: int = 2,
        generator_validation_retries: int = 1,
        reflection_validation_retries: int = 1,
    ) -> "LLMRuntimeConfig":
        """Build an ``LLMRuntimeConfig`` from process environment variables and optional ``.env``.

        Precedence matches ``OpenAICompatibleLLMBackend.from_env``:
        ``os.environ`` overrides ``.env`` values; ``LLM_BASE_URL`` defaults to OpenAI v1.
        """
        if mode == "deterministic":
            return cls(
                mode="deterministic",
                timeout_seconds=timeout_seconds,
                max_rate_limit_retries=max_rate_limit_retries,
                generator_validation_retries=generator_validation_retries,
                reflection_validation_retries=reflection_validation_retries,
            )

        file_vars = load_env_file(env_path)
        api_key_raw = (os.environ.get("LLM_API_KEY") or file_vars.get("LLM_API_KEY") or "").strip()
        model_raw = (os.environ.get("LLM_MODEL") or file_vars.get("LLM_MODEL") or "").strip()
        base_url_raw = (
            os.environ.get("LLM_BASE_URL")
            or file_vars.get("LLM_BASE_URL")
            or DEFAULT_LLM_BASE_URL
        ).strip()

        return cls(
            mode="live",
            model=model_raw or None,
            base_url=base_url_raw or DEFAULT_LLM_BASE_URL,
            api_key=SecretStr(api_key_raw) if api_key_raw else None,
            timeout_seconds=timeout_seconds,
            max_rate_limit_retries=max_rate_limit_retries,
            generator_validation_retries=generator_validation_retries,
            reflection_validation_retries=reflection_validation_retries,
        )

    def safe_metadata(self) -> dict[str, object]:
        """Return credential-free metadata safe for diagnostics, logs, and test reports."""
        return {
            "mode": self.mode,
            "model": self.model if self.mode == "live" else None,
            "base_url": self.base_url if self.mode == "live" else None,
            "has_api_key": bool(
                self.api_key is not None and self.api_key.get_secret_value().strip()
            ),
            "timeout_seconds": self.timeout_seconds,
            "max_rate_limit_retries": self.max_rate_limit_retries,
        }


def build_llm_backend(config: LLMRuntimeConfig | None) -> LLMBackend | None:
    """Instantiate an ``OpenAICompatibleLLMBackend`` only when ``config.mode == 'live'``.

    Returns ``None`` in deterministic mode without constructing any HTTP client.
    """
    if config is None or config.mode == "deterministic":
        return None

    # Re-verify invariants defensively in case of model_construct() bypass.
    api_key = config.api_key.get_secret_value().strip() if config.api_key is not None else ""
    model = (config.model or "").strip()
    if not api_key or not model:
        raise LLMProviderError(
            "invalid_input",
            "Configuration LLM live incomplète (LLM_API_KEY et LLM_MODEL requis).",
        )
    base_url = _validate_base_url(config.base_url)
    return OpenAICompatibleLLMBackend(
        api_key=api_key,
        model=model,
        base_url=base_url,
        timeout_seconds=config.timeout_seconds,
        max_rate_limit_retries=config.max_rate_limit_retries,
    )
