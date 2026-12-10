"""Deterministic OpenAI cost estimates based on documented standard rates.

Rates are USD per million tokens as verified on 2026-12-09. Keeping the table
in one module makes pricing changes explicit and reviewable.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class TokenRates:
    input_per_million: Decimal
    cached_input_per_million: Decimal
    output_per_million: Decimal


TOKEN_RATES: dict[str, TokenRates] = {
    "gpt-6.2-astra": TokenRates(Decimal("8"), Decimal("0.40"), Decimal("40")),
    "gpt-6.2-sol": TokenRates(Decimal("2"), Decimal("0.10"), Decimal("10")),
    "gpt-6.1-terra": TokenRates(Decimal("1"), Decimal("0.05"), Decimal("5")),
    "gpt-6-luna": TokenRates(Decimal("0.10"), Decimal("0.01"), Decimal("0.50")),
    "gpt-5.5": TokenRates(Decimal("5"), Decimal("0.50"), Decimal("30")),
}
EMBEDDING_RATES: dict[str, Decimal] = {
    "text-embedding-3-small": Decimal("0.02"),
    "text-embedding-3-large": Decimal("0.13"),
}
AUDIO_RATES_PER_MINUTE: dict[str, Decimal] = {
    "gpt-transcribe": Decimal("0.0045"),
    "gpt-4o-transcribe-diarize": Decimal("0.006"),
}
ONE_MILLION = Decimal(1_000_000)


def estimate_text_cost(model: str, input_tokens: int, output_tokens: int, cached_input_tokens: int = 0) -> Decimal:
    rates = TOKEN_RATES.get(model)
    if rates is None:
        raise ValueError(f"no verified price configured for model {model}")
    uncached = max(input_tokens - cached_input_tokens, 0)
    return (
        Decimal(uncached) * rates.input_per_million
        + Decimal(cached_input_tokens) * rates.cached_input_per_million
        + Decimal(output_tokens) * rates.output_per_million
    ) / ONE_MILLION


def estimate_embedding_cost(model: str, input_tokens: int) -> Decimal:
    rate = EMBEDDING_RATES.get(model)
    if rate is None:
        raise ValueError(f"no verified embedding price configured for model {model}")
    return Decimal(input_tokens) * rate / ONE_MILLION


def estimate_audio_cost(model: str, duration_seconds: float) -> Decimal:
    rate = AUDIO_RATES_PER_MINUTE.get(model)
    if rate is None:
        raise ValueError(f"no verified audio price configured for model {model}")
    return Decimal(str(duration_seconds)) / Decimal(60) * rate


class OpenAICostTracker:
    """Process-local accounting; persistent evaluation metrics can consume snapshots."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._total = Decimal("0")
        self._by_model: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))

    async def record(self, model: str, amount_usd: Decimal) -> None:
        async with self._lock:
            self._total += amount_usd
            self._by_model[model] += amount_usd

    async def snapshot(self) -> dict[str, object]:
        async with self._lock:
            return {
                "total_usd": float(self._total),
                "by_model_usd": {model: float(amount) for model, amount in self._by_model.items()},
            }
