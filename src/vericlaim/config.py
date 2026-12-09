"""Centralized configuration and Groq token pricing table for VeriClaim."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env", override=False)

# Exact per-token USD rates returned by Groq /openai/v1/models (used for LLMOps cost estimation;
# Free Developer Tier incurs $0.00 actual billing).
GROQ_TOKEN_PRICING_USD: dict[str, tuple[float, float]] = {
    "openai/gpt-oss-120b": (0.33e-6, 0.71e-6),
    "openai/gpt-oss-20b": (0.17e-6, 0.36e-6),
    "openai/gpt-oss-safeguard-20b": (0.17e-6, 0.36e-6),
    "qwen/qwen3.8-27b": (0.80e-6, 4.00e-6),
    "meta-llama/llama-prompt-guard-2-86m": (0.04e-6, 0.04e-6),
    "whisper-large-v3-turbo": (0.04e-6, 0.04e-6),
}


@dataclass(frozen=True)
class Settings:
    project_root: Path = PROJECT_ROOT
    schema_path: Path = PROJECT_ROOT / "contracts" / "evidence-store.schema.json"
    default_contract_path: Path = (
        PROJECT_ROOT / "data" / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md"
    )
    default_policies_path: Path = PROJECT_ROOT / "data" / "synthetic-dataset" / "policies.json"
    cache_dir: Path = PROJECT_ROOT / ".vericlaim_cache"
    results_dir: Path = PROJECT_ROOT / "results"
    # Saved run history (review queue + recent checks). Set VERICLAIM_RUNS_DIR=off to keep it in memory only.
    runs_dir: Path | None = field(
        default_factory=lambda: None
        if os.getenv("VERICLAIM_RUNS_DIR", "").strip().lower() in {"off", "none", "memory"}
        else Path(os.getenv("VERICLAIM_RUNS_DIR") or PROJECT_ROOT / ".vericlaim_runs")
    )

    groq_base_url: str = "https://api.groq.com/openai/v1"
    api_key: str = field(
        default_factory=lambda: os.getenv("GROQ_API_KEY") or os.getenv("LLM_API_KEY") or ""
    )
    arbiter_model: str = field(
        default_factory=lambda: os.getenv("LLM_MODEL", "openai/gpt-oss-120b")
    )
    fast_model: str = field(
        default_factory=lambda: os.getenv("LLM_FAST_MODEL", "openai/gpt-oss-20b")
    )
    vision_model: str = field(
        default_factory=lambda: os.getenv("VISION_LLM_MODEL", "qwen/qwen3.8-27b")
    )
    prompt_guard_model: str = field(
        default_factory=lambda: os.getenv(
            "PROMPT_GUARD_MODEL", "meta-llama/llama-prompt-guard-2-86m"
        )
    )
    # Score at/above which the Prompt Guard classifier marks a document as an injection attempt.
    # Kept high so ordinary repair estimates are never flagged; pattern matching still runs.
    prompt_guard_threshold: float = field(
        default_factory=lambda: float(os.getenv("PROMPT_GUARD_THRESHOLD", "0.90"))
    )
    audio_model: str = field(
        default_factory=lambda: os.getenv("AUDIO_MODEL", "whisper-large-v3-turbo")
    )

    fraud_review_threshold: float = 0.50
    min_auto_confidence: float = 0.70
    use_cache: bool = True
    # Parallelism for independent specialist calls (image/document/audio agents, multiple photos)
    max_parallel_calls: int = field(
        default_factory=lambda: max(1, int(os.getenv("VERICLAIM_MAX_PARALLEL", "4")))
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Process-wide Settings singleton (env/.env is read once; Settings is frozen)."""
    return Settings()


def estimate_cost_usd(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    in_rate, out_rate = GROQ_TOKEN_PRICING_USD.get(model, (0.33e-6, 0.71e-6))
    return round(prompt_tokens * in_rate + completion_tokens * out_rate, 7)
