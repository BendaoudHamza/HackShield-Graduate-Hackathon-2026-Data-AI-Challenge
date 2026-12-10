"""Small asynchronous adapter around the official OpenAI Python SDK."""

from __future__ import annotations

from dataclasses import dataclass
from collections import OrderedDict
from decimal import Decimal
from typing import TypeVar

from openai import AsyncOpenAI
from pydantic import BaseModel

from backend.providers.openai.config import OpenAISettings
from backend.providers.openai.costs import (
    OpenAICostTracker,
    estimate_audio_cost,
    estimate_embedding_cost,
    estimate_text_cost,
)
from backend.providers.openai.routing import OpenAIModelRouter, OpenAITask
from backend.security.prompts import UNTRUSTED_DATA_RULE, wrap_untrusted_claim_data


T = TypeVar("T", bound=BaseModel)


@dataclass(frozen=True, slots=True)
class StructuredResult:
    value: BaseModel
    model: str
    input_tokens: int
    output_tokens: int
    cached_input_tokens: int
    estimated_cost_usd: Decimal


class OpenAIProvider:
    def __init__(
        self,
        settings: OpenAISettings | None = None,
        *,
        client: AsyncOpenAI | None = None,
        cost_tracker: OpenAICostTracker | None = None,
    ) -> None:
        self.settings = settings or OpenAISettings()
        self.router = OpenAIModelRouter(self.settings)
        self.cost_tracker = cost_tracker or OpenAICostTracker()
        self._owns_client = client is None
        self._embedding_cache: OrderedDict[tuple[str, str], list[float]] = OrderedDict()
        self._embedding_cache_size = 256
        self.client = client or AsyncOpenAI(
            api_key=self.settings.require_api_key(),
            base_url=str(self.settings.base_url).rstrip("/"),
            timeout=self.settings.timeout_seconds,
            max_retries=self.settings.max_retries,
        )

    async def close(self) -> None:
        if self._owns_client:
            await self.client.close()

    async def parse_structured(
        self,
        *,
        task: OpenAITask,
        response_model: type[T],
        instructions: str,
        input_text: str,
        max_output_tokens: int | None = None,
    ) -> StructuredResult:
        route = self.router.route(task)
        output_limit = min(max_output_tokens or self.settings.max_output_tokens, self.settings.max_output_tokens)
        protected_instructions = f"{instructions}\n\n{UNTRUSTED_DATA_RULE}"
        protected_input = wrap_untrusted_claim_data(input_text)
        approximate_input_tokens = max((len(protected_instructions) + len(protected_input) + 3) // 4, 1)
        upper_bound = estimate_text_cost(route.model, approximate_input_tokens, output_limit)
        if upper_bound > Decimal(str(self.settings.max_estimated_cost_usd)):
            raise RuntimeError("OpenAI request exceeds the configured preflight cost budget")
        response = await self.client.responses.parse(
            model=route.model,
            reasoning={"effort": route.reasoning_effort} if route.reasoning_effort else None,
            instructions=protected_instructions,
            input=protected_input,
            text_format=response_model,
            max_output_tokens=output_limit,
            store=False,
        )
        if response.output_parsed is None:
            raise RuntimeError("OpenAI returned no schema-valid structured output")

        usage = response.usage
        input_tokens = int(usage.input_tokens if usage else 0)
        output_tokens = int(usage.output_tokens if usage else 0)
        details = getattr(usage, "input_tokens_details", None) if usage else None
        cached_tokens = int(getattr(details, "cached_tokens", 0) or 0)
        cost = estimate_text_cost(route.model, input_tokens, output_tokens, cached_tokens)
        if cost > Decimal(str(self.settings.max_estimated_cost_usd)):
            raise RuntimeError("OpenAI response exceeded the configured per-call cost budget")
        await self.cost_tracker.record(route.model, cost)
        return StructuredResult(response.output_parsed, route.model, input_tokens, output_tokens, cached_tokens, cost)

    async def parse_structured_content(
        self,
        *,
        task: OpenAITask,
        response_model: type[T],
        instructions: str,
        content: list[dict[str, object]],
        max_output_tokens: int | None = None,
    ) -> StructuredResult:
        """Structured multimodal call through the same routing, budgets and tracker."""

        route = self.router.route(task)
        output_limit = min(max_output_tokens or self.settings.max_output_tokens, self.settings.max_output_tokens)
        protected_instructions = f"{instructions}\n\n{UNTRUSTED_DATA_RULE}"
        text_chars = sum(
            len(str(item.get("text", "")))
            for item in content
            if item.get("type") == "input_text"
        )
        image_count = sum(item.get("type") == "input_image" for item in content)
        approximate_input_tokens = max((len(protected_instructions) + text_chars + 3) // 4, 1) + 2000 * image_count
        upper_bound = estimate_text_cost(route.model, approximate_input_tokens, output_limit)
        if upper_bound > Decimal(str(self.settings.max_estimated_cost_usd)):
            raise RuntimeError("OpenAI multimodal request exceeds the configured preflight cost budget")
        response = await self.client.responses.parse(
            model=route.model,
            reasoning={"effort": route.reasoning_effort} if route.reasoning_effort else None,
            instructions=protected_instructions,
            input=[{"role": "user", "content": content}],
            text_format=response_model,
            max_output_tokens=output_limit,
            store=False,
        )
        if response.output_parsed is None:
            raise RuntimeError("OpenAI returned no schema-valid structured output")
        usage = response.usage
        input_tokens = int(usage.input_tokens if usage else 0)
        output_tokens = int(usage.output_tokens if usage else 0)
        details = getattr(usage, "input_tokens_details", None) if usage else None
        cached_tokens = int(getattr(details, "cached_tokens", 0) or 0)
        cost = estimate_text_cost(route.model, input_tokens, output_tokens, cached_tokens)
        if cost > Decimal(str(self.settings.max_estimated_cost_usd)):
            raise RuntimeError("OpenAI multimodal response exceeded the configured per-call cost budget")
        await self.cost_tracker.record(route.model, cost)
        return StructuredResult(response.output_parsed, route.model, input_tokens, output_tokens, cached_tokens, cost)

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts or any(not text.strip() for text in texts):
            raise ValueError("embedding inputs must be non-empty strings")
        route = self.router.route(OpenAITask.EMBEDDING)
        keys = [(route.model, text) for text in texts]
        missing = list(dict.fromkeys(text for key, text in zip(keys, texts, strict=True) if key not in self._embedding_cache))
        if not missing:
            for key in keys:
                self._embedding_cache.move_to_end(key)
            return [self._embedding_cache[key] for key in keys]

        approximate_tokens = max(sum(len(text) for text in missing) // 4, 1)
        upper_bound = estimate_embedding_cost(route.model, approximate_tokens)
        if upper_bound > Decimal(str(self.settings.max_estimated_cost_usd)):
            raise RuntimeError("OpenAI embedding request exceeds the configured preflight cost budget")
        response = await self.client.embeddings.create(
            model=route.model,
            input=missing,
            encoding_format="float",
        )
        cost = estimate_embedding_cost(route.model, int(response.usage.prompt_tokens))
        if cost > Decimal(str(self.settings.max_estimated_cost_usd)):
            raise RuntimeError("OpenAI embedding request exceeded the configured per-call cost budget")
        await self.cost_tracker.record(route.model, cost)
        vectors = [item.embedding for item in sorted(response.data, key=lambda item: item.index)]
        if len(vectors) != len(missing):
            raise RuntimeError("OpenAI returned an unexpected number of embeddings")
        for text, vector in zip(missing, vectors, strict=True):
            key = (route.model, text)
            self._embedding_cache[key] = vector
            self._embedding_cache.move_to_end(key)
        while len(self._embedding_cache) > self._embedding_cache_size:
            self._embedding_cache.popitem(last=False)
        return [self._embedding_cache[key] for key in keys]

    async def moderate_text(self, text: str) -> bool:
        route = self.router.route(OpenAITask.MODERATION)
        response = await self.client.moderations.create(model=route.model, input=text)
        return any(result.flagged for result in response.results)

    async def transcribe(
        self,
        *,
        file_bytes: bytes,
        filename: str,
        duration_seconds: float,
        diarize: bool = False,
    ) -> object:
        """Transcribe one bounded file without persisting or logging its bytes."""

        if not file_bytes or duration_seconds <= 0:
            raise ValueError("a non-empty audio file and positive duration are required")
        task = OpenAITask.DIARIZATION if diarize else OpenAITask.TRANSCRIPTION
        route = self.router.route(task)
        cost = estimate_audio_cost(route.model, duration_seconds)
        if cost > Decimal(str(self.settings.max_estimated_cost_usd)):
            raise RuntimeError("OpenAI transcription exceeds the configured preflight cost budget")
        options: dict[str, object] = {"model": route.model, "file": (filename, file_bytes)}
        if diarize:
            options["response_format"] = "diarized_json"
            if duration_seconds > 30:
                options["chunking_strategy"] = "auto"
        response = await self.client.audio.transcriptions.create(**options)
        await self.cost_tracker.record(route.model, cost)
        return response
