"""Implémentation du GeneratorAgent (propriété Yassir)."""

import json
import time
from typing import Any

from pydantic import ValidationError

from vericlaim.agents.generator.models import GeneratorConfig, GeneratorInput, GeneratorOutput
from vericlaim.agents.generator.prompts import (
    GENERATOR_SYSTEM_PROMPT,
    serialize_generator_context,
)
from vericlaim.analysis.consistency import analyze_evidence_consistency
from vericlaim.analysis.llm import LLMBackend
from vericlaim.analysis.validator import AgentOutputValidationError, _strip_markdown_json_fence
from vericlaim.schemas.analysis import AgentExecutionMetrics
from vericlaim.schemas.claim import IngestionError


class GeneratorAgent:
    """Agent responsable uniquement de l'analyse initiale structurée (sans réflexion ni outils)."""

    def __init__(
        self,
        backend: LLMBackend | None = None,
        config: GeneratorConfig | None = None,
    ) -> None:
        self._backend = backend
        self._config = config or GeneratorConfig()

    def run(self, generator_input: GeneratorInput) -> GeneratorOutput:
        if not isinstance(generator_input, GeneratorInput):
            raise IngestionError("invalid_input", "Un GeneratorInput valide est requis.")

        t_start = time.perf_counter()
        ctx = generator_input.context.model_copy(deep=True)
        user_content = serialize_generator_context(generator_input)
        context_chars = len(user_content)

        if self._backend is None:
            baseline = analyze_evidence_consistency(ctx.evidence_store)
            elapsed_ms = round((time.perf_counter() - t_start) * 1000, 2)
            return GeneratorOutput(
                claim_id=ctx.claim_id,
                incident_category=baseline.incident_category,
                relevance_assessments=list(baseline.relevance),
                consistency_findings=list(baseline.findings),
                limitations=list(baseline.limitations),
                metrics=AgentExecutionMetrics(
                    llm_calls=0,
                    latency_ms=elapsed_ms,
                    context_chars=context_chars,
                ),
            )

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": GENERATOR_SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ]
        llm_calls = 0
        validation_retries = 0
        prompt_tokens = 0
        completion_tokens = 0
        has_tokens = False
        http_429_count = 0
        rate_limit_retries = 0

        while True:
            response = self._backend.complete(messages, [])
            llm_calls += 1
            http_429_count += response.http_429_count
            rate_limit_retries += response.retry_count
            if response.prompt_tokens is not None:
                prompt_tokens += response.prompt_tokens
                has_tokens = True
            if response.completion_tokens is not None:
                completion_tokens += response.completion_tokens
                has_tokens = True

            if response.tool_calls:
                raise AgentOutputValidationError(
                    "extraction_failed",
                    "GeneratorAgent ne doit pas demander d'appels d'outils.",
                    source_ref=ctx.claim_id,
                )
            if response.content is None:
                raise AgentOutputValidationError(
                    "extraction_failed",
                    "Réponse vide du GeneratorAgent.",
                    source_ref=ctx.claim_id,
                )

            try:
                parsed = json.loads(_strip_markdown_json_fence(response.content))
                if not isinstance(parsed, dict):
                    raise ValueError("La sortie GeneratorAgent doit être un objet JSON.")
                if "claim_id" in parsed and parsed["claim_id"] != ctx.claim_id:
                    raise ValueError(
                        f"claim_id incohérent : {parsed['claim_id']!r} != {ctx.claim_id!r}."
                    )
                parsed.setdefault("claim_id", ctx.claim_id)
                parsed.pop("metrics", None)
                output = GeneratorOutput.model_validate(parsed)
                elapsed_ms = round((time.perf_counter() - t_start) * 1000, 2)
                return output.model_copy(
                    update={
                        "metrics": AgentExecutionMetrics(
                            llm_calls=llm_calls,
                            prompt_tokens=prompt_tokens if has_tokens else None,
                            completion_tokens=completion_tokens if has_tokens else None,
                            latency_ms=elapsed_ms,
                            http_429_count=http_429_count,
                            rate_limit_retries=rate_limit_retries,
                            validation_retries=validation_retries,
                            context_chars=context_chars,
                        )
                    }
                )
            except (json.JSONDecodeError, ValueError, ValidationError) as exc:
                if validation_retries >= self._config.max_validation_retries:
                    raise AgentOutputValidationError(
                        "extraction_failed",
                        f"Sortie GeneratorAgent invalide : {exc}",
                        source_ref=ctx.claim_id,
                    ) from exc
                validation_retries += 1
                messages.append({"role": "assistant", "content": response.content})
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            f"Sortie JSON invalide ({exc}). Corrige uniquement le JSON pour "
                            "respecter le schéma GeneratorOutput."
                        ),
                    }
                )

