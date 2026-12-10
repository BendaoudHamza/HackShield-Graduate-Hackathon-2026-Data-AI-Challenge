"""LiteLLM client for OpenRouter: structured output, cost tracking, deterministic fallback."""

from vericlaim.llm.client import LLMClient, LLMResult
from vericlaim.llm.errors import (
    LLMCallError,
    LLMError,
    LLMOutputError,
    LLMUnavailableError,
    redact,
)

__all__ = [
    "LLMCallError",
    "LLMClient",
    "LLMError",
    "LLMOutputError",
    "LLMResult",
    "LLMUnavailableError",
    "redact",
]
