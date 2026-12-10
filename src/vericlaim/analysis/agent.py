"""Agent hybride d'analyse de pertinence et de cohérence (LLM + outils Python + validation)."""

import json
import logging
import time
from typing import Any

from vericlaim.analysis.llm import DeterministicToolUsingBackend, LLMBackend
from vericlaim.analysis.relevance import classify_evidence_relevance
from vericlaim.analysis.tools import EvidenceToolRegistry
from vericlaim.analysis.validator import AgentOutputValidationError, validate_agent_output
from vericlaim.schemas.analysis import AgentExecutionMetrics, ConsistencyAnalysisResult
from vericlaim.schemas.claim import IngestionError, NormalizedClaim
from vericlaim.schemas.evidence import EvidenceStore

logger = logging.getLogger(__name__)

_CONTEXT_NOISE_ATTRS = frozenset(
    {
        "document_format",
        "image_format",
        "visual_cues",
        "product",
        "deductible_eur",
        "effective_from",
        "effective_to",
    }
)

_SYSTEM_PROMPT = """Tu es l'EvidenceAnalysisAgent de VeriClaim. Évalue pertinence et cohérence entre preuves.

Règles :
1. Évalue d'abord la pertinence. Si precomputed_tool_results est fourni, ne redemande pas ces outils et rends le JSON final. Sinon appelle en un seul tour les outils applicables aux preuves relevant uniquement (compare_dates, compare_amounts, compare_damage_locations, get_svg_analysis).
2. N'invente ni résultat d'outil ni evidence_id. Côté conducteur = côté gauche (conduite à gauche).
3. Statuts de cohérence :
   - inconsistent : contradiction factuelle/sémantique entre preuves relevant.
   - ambiguous : insuffisance réelle empêchant de conclure sur les contrôles applicables (ex. collision sans devis de réparation, ou image ambiguë / sans dommage visible avec damage_detected=false : l'absence de dommage visible sans conflit de zone est ambiguous, jamais inconsistent) ; jamais assimilé à une fraude.
   - consistent : contrôles applicables sans contradiction et informations suffisantes.
4. not_applicable et uncertain :
   - Devis carrosserie sur panne mécanique = not_applicable pour TOUTES ses preuves (même préfixe source_ref) ; ignore tout résultat precomputed_tool_results calculé dessus, passe ses contrôles croisés en outcome="skipped" (IDs dans excluded_evidence_ids) et laisse evidence_sufficiency en consistent (si aucune autre preuve applicable ne manque).
   - Preuve not_applicable ou uncertain JAMAIS dans evidence_ids de inconsistent (ni not_applicable dans ambiguous).
5. Interdictions : aucun score de fraude, aucune décision de couverture/indemnisation, aucun champ racine supplémentaire.
6. JSON strict :
{
  "incident_category": "collision" | "mechanical_failure" | "other" | "unknown",
  "relevance_assessments": [
    {"evidence_id": "<ID exact>", "status": "relevant" | "not_applicable" | "uncertain", "reason": "<court fr>", "evidence_domain": "claim_declaration" | "policy" | "bodywork_repair" | "mechanical_repair" | "bodywork_visual" | "audio_statement" | "unknown"}
  ],
  "consistency_findings": [
    {"check": "incident_vs_document_date" | "declared_vs_estimate_amount" | "incident_vs_estimate_damage" | "declared_vs_visual_damage" | "evidence_sufficiency", "outcome": "consistent" | "ambiguous" | "inconsistent" | "skipped", "message": "<fr>", "evidence_ids": ["<IDs>"], "excluded_evidence_ids": ["<IDs>"]}
  ],
  "limitations": ["<limites>"]
}
Contraintes : 1 entrée par evidence_id dans relevance_assessments ; tout finding consistent (hors evidence_sufficiency) ou inconsistent cite >=1 evidence_id existant."""


def _serialize_structured_context(
    claim: NormalizedClaim,
    store: EvidenceStore,
    *,
    precomputed_tool_results: dict[str, Any] | None = None,
) -> str:
    """Sérialise un contexte compact sans duplication ni attributs techniques superflus."""
    compact_evidences: list[dict[str, Any]] = []
    has_form_incident_type = False
    has_form_description = False
    for ev in store.evidences:
        if ev.source_type == "form":
            if "incident_type" in ev.attributes:
                has_form_incident_type = True
            if "description" in ev.attributes:
                has_form_description = True
        item: dict[str, Any] = {
            "evidence_id": ev.evidence_id,
            "source_type": ev.source_type,
            "source_ref": ev.source_ref,
        }
        filtered_attrs = {k: v for k, v in ev.attributes.items() if k not in _CONTEXT_NOISE_ATTRS}
        if filtered_attrs:
            item["attributes"] = filtered_attrs
        else:
            item["claim"] = ev.claim
        compact_evidences.append(item)

    payload: dict[str, Any] = {
        "claim_id": claim.claim_id,
        "evidences": compact_evidences,
    }
    if not has_form_incident_type:
        payload["incident_type"] = claim.incident.incident_type
    if not has_form_description:
        payload["description"] = claim.incident.description
    if store.consistency.issues:
        payload["ingestion_issues"] = store.consistency.issues
    if precomputed_tool_results:
        payload["precomputed_tool_results"] = precomputed_tool_results
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


class EvidenceAnalysisAgent:
    """Orchestrateur borné reliant un LLM backend, les outils Python et la couche de validation."""

    def __init__(
        self,
        backend: LLMBackend | None = None,
        *,
        max_tool_rounds: int = 5,
        max_validation_retries: int = 0,
        max_tool_workers: int = 4,
        precompute_independent_tools: bool = False,
    ) -> None:
        if max_tool_rounds < 1:
            raise ValueError("max_tool_rounds doit être >= 1.")
        if max_validation_retries < 0:
            raise ValueError("max_validation_retries doit être >= 0.")
        if max_tool_workers < 1:
            raise ValueError("max_tool_workers doit être >= 1.")
        self._backend: LLMBackend = backend or DeterministicToolUsingBackend()
        self._max_tool_rounds = max_tool_rounds
        self._max_validation_retries = max_validation_retries
        self._max_tool_workers = max_tool_workers
        self._precompute_independent_tools = precompute_independent_tools

    def analyze(
        self,
        claim: NormalizedClaim,
        store: EvidenceStore,
    ) -> ConsistencyAnalysisResult:
        if not isinstance(claim, NormalizedClaim):
            raise IngestionError("invalid_input", "Un NormalizedClaim valide est requis.")
        if not isinstance(store, EvidenceStore):
            raise IngestionError("invalid_input", "Un EvidenceStore valide est requis.")
        if claim.claim_id != store.claim_id:
            raise IngestionError(
                "invalid_input",
                f"Incohérence d'identifiant : claim={claim.claim_id} vs store={store.claim_id}.",
                source_ref=store.claim_id,
            )

        t_start = time.perf_counter()
        claim_copy = claim.model_copy(deep=True)
        store_copy = store.model_copy(deep=True)
        registry = EvidenceToolRegistry(claim_copy, store_copy)
        applicable_tools = registry.applicable_tool_schemas()
        applicable_names = {t["function"]["name"] for t in applicable_tools}

        precomputed_results: dict[str, Any] | None = None
        if self._precompute_independent_tools:
            _, prelim_relevance = classify_evidence_relevance(store_copy)
            prelim_map = {r.evidence_id: r.status for r in prelim_relevance}
            has_relevant_pdf = any(
                ev.source_type == "pdf" and prelim_map.get(ev.evidence_id) == "relevant"
                for ev in store_copy.evidences
            )
            has_relevant_image = any(
                ev.source_type == "image" and prelim_map.get(ev.evidence_id) == "relevant"
                for ev in store_copy.evidences
            )

            precompute_calls: list[tuple[str, dict[str, Any] | None]] = []
            if "analyze_text_lexically" in applicable_names and claim_copy.incident.description.strip():
                precompute_calls.append(
                    ("analyze_text_lexically", {"text": claim_copy.incident.description})
                )
            if "get_svg_analysis" in applicable_names and has_relevant_image:
                precompute_calls.append(("get_svg_analysis", {}))
            if has_relevant_pdf:
                for tool_name in ("compare_dates", "compare_amounts"):
                    if tool_name in applicable_names:
                        precompute_calls.append((tool_name, {}))
            if "compare_damage_locations" in applicable_names and (has_relevant_pdf or has_relevant_image):
                precompute_calls.append(("compare_damage_locations", {}))

            if precompute_calls:
                batch_out = registry.execute_batch(precompute_calls, max_workers=self._max_tool_workers)
                precomputed_results = {
                    name: res for (name, _), res in zip(precompute_calls, batch_out)
                }
            active_tools: list[dict[str, Any]] = []
        else:
            active_tools = applicable_tools

        user_context = _serialize_structured_context(
            claim_copy,
            store_copy,
            precomputed_tool_results=precomputed_results,
        )
        context_chars = len(user_context)

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": user_context},
        ]

        tool_rounds = 0
        validation_retries = 0
        llm_calls = 0
        total_prompt_tokens = 0
        total_completion_tokens = 0
        has_token_usage = False
        http_429_count = 0
        rate_limit_retries = 0

        while tool_rounds < self._max_tool_rounds:
            response = self._backend.complete(messages, active_tools)
            llm_calls += 1
            http_429_count += response.http_429_count
            rate_limit_retries += response.retry_count
            if response.prompt_tokens is not None:
                total_prompt_tokens += response.prompt_tokens
                has_token_usage = True
            if response.completion_tokens is not None:
                total_completion_tokens += response.completion_tokens
                has_token_usage = True

            if response.tool_calls:
                tool_rounds += 1
                messages.append(
                    {
                        "role": "assistant",
                        "content": response.content,
                        "tool_calls": [
                            {
                                "id": tc.id,
                                "type": "function",
                                "function": {
                                    "name": tc.name,
                                    "arguments": json.dumps(
                                        tc.arguments, ensure_ascii=False, separators=(",", ":")
                                    ),
                                },
                                **({"extra_content": tc.extra_content} if tc.extra_content is not None else {}),
                            }
                            for tc in response.tool_calls
                        ],
                    }
                )
                batch_results = registry.execute_batch(
                    [(tc.name, tc.arguments) for tc in response.tool_calls],
                    max_workers=self._max_tool_workers,
                )
                for tc, tool_result in zip(response.tool_calls, batch_results):
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc.id,
                            "name": tc.name,
                            "content": json.dumps(tool_result, ensure_ascii=False, separators=(",", ":")),
                        }
                    )
                called_tools = {c["tool"] for c in registry.calls}
                if (applicable_names - {"validate_evidence_references"}).issubset(called_tools):
                    active_tools = []
                continue

            if response.content is None:
                logger.warning("Réponse LLM vide sans appel d'outil pour %s.", store_copy.claim_id)
                raise AgentOutputValidationError(
                    "extraction_failed",
                    "Réponse LLM vide sans appel d'outil.",
                    source_ref=store_copy.claim_id,
                )

            try:
                result = validate_agent_output(
                    response.content,
                    store=store_copy,
                    tool_calls_used=[c["tool"] for c in registry.calls],
                )
                elapsed_ms = round((time.perf_counter() - t_start) * 1000, 2)
                return result.model_copy(
                    update={
                        "metrics": AgentExecutionMetrics(
                            llm_calls=llm_calls,
                            prompt_tokens=total_prompt_tokens if has_token_usage else None,
                            completion_tokens=total_completion_tokens if has_token_usage else None,
                            latency_ms=elapsed_ms,
                            http_429_count=http_429_count,
                            rate_limit_retries=rate_limit_retries,
                            validation_retries=validation_retries,
                            tool_calls_total=len(registry.calls),
                            parallel_tool_calls=registry.parallel_tool_calls,
                            cache_hits=registry.cache_hits,
                            tool_execution_ms=registry.tool_execution_ms,
                            context_chars=context_chars,
                        )
                    }
                )
            except AgentOutputValidationError as exc:
                if validation_retries >= self._max_validation_retries:
                    raise
                validation_retries += 1
                messages.append({"role": "assistant", "content": response.content})
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            f"Ta réponse JSON précédente a été rejetée par le validateur : {exc.message}\n"
                            "Corrige uniquement le format et les citations pour respecter exactement le schéma JSON demandé."
                        ),
                    }
                )

        logger.warning(
            "Nombre maximal d'itérations d'outils dépassé (%s) pour %s.",
            self._max_tool_rounds,
            store_copy.claim_id,
        )
        raise AgentOutputValidationError(
            "extraction_failed",
            f"Nombre maximal d'itérations d'outils dépassé ({self._max_tool_rounds}).",
            source_ref=store_copy.claim_id,
        )
