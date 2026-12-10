"""Implémentation du ReflectionAgent (propriété Yassir) — aucune dépendance sur GeneratorAgent."""

import json
import time
from typing import Any

from pydantic import ValidationError

from vericlaim.agents.reflection.models import (
    ReflectionConfig,
    ReflectionCritique,
    ReflectionInput,
    ReflectionOutput,
)
from vericlaim.agents.reflection.prompts import (
    REFLECTION_SYSTEM_PROMPT,
    serialize_reflection_context,
)
from vericlaim.analysis.llm import LLMBackend
from vericlaim.analysis.relevance import classify_evidence_relevance
from vericlaim.analysis.validator import AgentOutputValidationError, _strip_markdown_json_fence
from vericlaim.schemas.analysis import AgentExecutionMetrics, ConsistencyFinding
from vericlaim.schemas.claim import IngestionError


class ReflectionAgent:
    """Critique, vérifie et corrige si nécessaire la sortie initiale sans ré-exécuter d'outils."""

    def __init__(
        self,
        backend: LLMBackend | None = None,
        config: ReflectionConfig | None = None,
    ) -> None:
        self._backend = backend
        self._config = config or ReflectionConfig()

    def run(self, reflection_input: ReflectionInput) -> ReflectionOutput:
        if not isinstance(reflection_input, ReflectionInput):
            raise IngestionError("invalid_input", "Un ReflectionInput valide est requis.")

        t_start = time.perf_counter()
        if self._backend is None:
            return self._run_deterministic(reflection_input, t_start)

        return self._run_llm(reflection_input, t_start)

    def _run_deterministic(self, reflection_input: ReflectionInput, t_start: float) -> ReflectionOutput:
        ctx = reflection_input.context
        store = ctx.evidence_store
        gen = reflection_input.generator_output.model_copy(deep=True)
        valid_ids = {ev.evidence_id for ev in store.evidences}
        ev_by_id = {ev.evidence_id: ev for ev in store.evidences}
        user_content = serialize_reflection_context(reflection_input)

        # 1. Rejet immédiat en cas de référence evidence_id inventée ou inconnue
        unknown_rel = [r.evidence_id for r in gen.relevance_assessments if r.evidence_id not in valid_ids]
        unknown_finding_ids = [
            eid
            for f in gen.consistency_findings
            for eid in (*f.evidence_ids, *f.excluded_evidence_ids)
            if eid not in valid_ids
        ]
        if unknown_rel or unknown_finding_ids:
            bad_ids = sorted(set(unknown_rel + unknown_finding_ids))
            elapsed_ms = round((time.perf_counter() - t_start) * 1000, 2)
            return ReflectionOutput(
                claim_id=ctx.claim_id,
                decision="rejected",
                justification=f"Références de preuves inexistantes détectées : {bad_ids}.",
                critiques=[
                    ReflectionCritique(
                        category="invalid_evidence_reference",
                        severity="error",
                        message=f"Identifiant(s) absent(s) de l'EvidenceStore : {', '.join(bad_ids)}.",
                        evidence_ids=[],
                    )
                ],
                corrected_output=None,
                requires_human_review=True,
                metrics=AgentExecutionMetrics(
                    llm_calls=0,
                    latency_ms=elapsed_ms,
                    context_chars=len(user_content),
                ),
            )

        critiques: list[ReflectionCritique] = []
        corrected = gen.model_copy(deep=True)

        # 2. Compléter toute preuve manquante dans relevance_assessments sans inventer d'ID
        rel_map = {r.evidence_id: r for r in corrected.relevance_assessments}
        if len(rel_map) < len(valid_ids):
            _, fallback_rel = classify_evidence_relevance(store)
            fallback_by_id = {r.evidence_id: r for r in fallback_rel}
            missing = [ev.evidence_id for ev in store.evidences if ev.evidence_id not in rel_map]
            for eid in missing:
                rel_map[eid] = fallback_by_id[eid]
            corrected.relevance_assessments = [rel_map[ev.evidence_id] for ev in store.evidences]
            critiques.append(
                ReflectionCritique(
                    category="insufficient_evidence",
                    severity="warning",
                    message="Complément de pertinence ajouté pour des preuves omises.",
                    evidence_ids=missing,
                )
            )

        # 3. Corriger les conclusions illégales ou non étayées dans consistency_findings
        new_findings: list[ConsistencyFinding] = []
        for finding in corrected.consistency_findings:
            updated_finding = finding.model_copy(deep=True)

            if updated_finding.check == "declared_vs_visual_damage" and updated_finding.outcome == "inconsistent":
                cited_images = [
                    ev_by_id[eid]
                    for eid in updated_finding.evidence_ids
                    if ev_by_id[eid].source_type == "image"
                ]
                if cited_images and all(
                    img.attributes.get("damage_detected") is False for img in cited_images
                ):
                    updated_finding.outcome = "ambiguous"
                    updated_finding.message = (
                        "Aucune contradiction visuelle établie : image(s) sans dommage détecté "
                        "(damage_detected=false) ; statut ramené à ambiguous."
                    )
                    critiques.append(
                        ReflectionCritique(
                            category="unsupported_conclusion",
                            severity="warning",
                            message="Une image sans dommage visible ne prouve pas une contradiction visuelle.",
                            evidence_ids=list(updated_finding.evidence_ids),
                        )
                    )

            if updated_finding.outcome == "inconsistent":
                non_relevant = [
                    eid for eid in updated_finding.evidence_ids if rel_map[eid].status != "relevant"
                ]
                if non_relevant:
                    not_app = [eid for eid in non_relevant if rel_map[eid].status == "not_applicable"]
                    updated_finding.evidence_ids = [
                        eid for eid in updated_finding.evidence_ids if eid not in non_relevant
                    ]
                    if not_app:
                        updated_finding.excluded_evidence_ids = list(
                            dict.fromkeys([*updated_finding.excluded_evidence_ids, *not_app])
                        )
                        updated_finding.outcome = "skipped"
                        updated_finding.message = (
                            "Contrôle ignoré : fondé sur des preuves non applicables."
                        )
                    else:
                        updated_finding.outcome = "ambiguous"
                        updated_finding.message = (
                            "Contrôle ambigu : fondé sur une preuve de pertinence incertaine."
                        )
                    critiques.append(
                        ReflectionCritique(
                            category="irrelevant_evidence",
                            severity="warning",
                            message="Exclusion des preuves non pertinentes d'un constat de contradiction.",
                            evidence_ids=non_relevant,
                        )
                    )

            elif updated_finding.outcome == "ambiguous":
                not_app = [
                    eid
                    for eid in updated_finding.evidence_ids
                    if rel_map[eid].status == "not_applicable"
                ]
                if not_app:
                    updated_finding.evidence_ids = [
                        eid for eid in updated_finding.evidence_ids if eid not in not_app
                    ]
                    updated_finding.excluded_evidence_ids = list(
                        dict.fromkeys([*updated_finding.excluded_evidence_ids, *not_app])
                    )
                    critiques.append(
                        ReflectionCritique(
                            category="irrelevant_evidence",
                            severity="warning",
                            message="Retrait d'une preuve not_applicable citée dans un finding ambiguous.",
                            evidence_ids=not_app,
                        )
                    )

            new_findings.append(updated_finding)
        corrected.consistency_findings = new_findings

        # 4. Vérifier si une contradiction présente dans tool_results a été omise
        tool_checks = (
            ("compare_dates", "incident_vs_document_date", "Contradiction temporelle confirmée par compare_dates."),
            ("compare_amounts", "declared_vs_estimate_amount", "Écart de montant confirmé par compare_amounts."),
        )
        for tool_name, check_name, msg in tool_checks:
            res = ctx.tool_results.get(tool_name)
            if not isinstance(res, dict) or res.get("status") != "inconsistent":
                continue
            tool_eids = [eid for eid in res.get("evidence_ids", []) if eid in valid_ids]
            if not tool_eids or not all(rel_map[eid].status == "relevant" for eid in tool_eids):
                continue
            already_inconsistent = any(
                f.check == check_name and f.outcome == "inconsistent" for f in corrected.consistency_findings
            )
            if not already_inconsistent:
                corrected.consistency_findings = [
                    f for f in corrected.consistency_findings if f.check != check_name
                ]
                corrected.consistency_findings.append(
                    ConsistencyFinding(
                        check=check_name,
                        outcome="inconsistent",
                        message=msg,
                        evidence_ids=tool_eids,
                    )
                )
                critiques.append(
                    ReflectionCritique(
                        category="missing_contradiction",
                        severity="warning",
                        message=f"Contradiction déterministe de {tool_name} réintégrée ({check_name}).",
                        evidence_ids=tool_eids,
                    )
                )

        elapsed_ms = round((time.perf_counter() - t_start) * 1000, 2)
        metrics = AgentExecutionMetrics(
            llm_calls=0,
            latency_ms=elapsed_ms,
            context_chars=len(user_content),
        )
        if critiques:
            return ReflectionOutput(
                claim_id=ctx.claim_id,
                decision="corrected",
                justification=f"{len(critiques)} ajustement(s) appliqué(s) par le ReflectionAgent.",
                critiques=critiques,
                corrected_output=corrected,
                requires_human_review=False,
                metrics=metrics,
            )

        return ReflectionOutput(
            claim_id=ctx.claim_id,
            decision="approved",
            justification="Analyse initiale cohérente et étayée par les preuves et outils.",
            critiques=[],
            corrected_output=None,
            requires_human_review=False,
            metrics=metrics,
        )

    def _run_llm(self, reflection_input: ReflectionInput, t_start: float) -> ReflectionOutput:
        assert self._backend is not None
        ctx = reflection_input.context
        valid_ids = {ev.evidence_id for ev in ctx.evidence_store.evidences}
        user_content = serialize_reflection_context(reflection_input)
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": REFLECTION_SYSTEM_PROMPT},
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
                    "ReflectionAgent ne doit jamais appeler ou ré-exécuter les outils Python.",
                    source_ref=ctx.claim_id,
                )
            if response.content is None:
                raise AgentOutputValidationError(
                    "extraction_failed",
                    "Réponse vide du ReflectionAgent.",
                    source_ref=ctx.claim_id,
                )

            try:
                parsed = json.loads(_strip_markdown_json_fence(response.content))
                if not isinstance(parsed, dict):
                    raise ValueError("La sortie ReflectionAgent doit être un objet JSON.")
                if "claim_id" in parsed and parsed["claim_id"] != ctx.claim_id:
                    raise ValueError(
                        f"claim_id incohérent : {parsed['claim_id']!r} != {ctx.claim_id!r}."
                    )
                parsed.setdefault("claim_id", ctx.claim_id)
                parsed.pop("metrics", None)
                output = ReflectionOutput.model_validate(parsed)

                # Aucune invention d'evidence_id autorisée dans critiques ou corrected_output
                for critique in output.critiques:
                    bad = [eid for eid in critique.evidence_ids if eid not in valid_ids]
                    if bad:
                        raise ValueError(f"evidence_id inventé dans critiques : {bad}")
                if output.corrected_output is not None:
                    for rel in output.corrected_output.relevance_assessments:
                        if rel.evidence_id not in valid_ids:
                            raise ValueError(f"evidence_id inventé dans corrected_output : {rel.evidence_id}")
                    for f in output.corrected_output.consistency_findings:
                        bad = [eid for eid in (*f.evidence_ids, *f.excluded_evidence_ids) if eid not in valid_ids]
                        if bad:
                            raise ValueError(f"evidence_id inventé dans corrected_output : {bad}")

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
                            context_chars=len(user_content),
                        )
                    }
                )
            except (json.JSONDecodeError, ValueError, ValidationError) as exc:
                if validation_retries >= self._config.max_validation_retries:
                    raise AgentOutputValidationError(
                        "extraction_failed",
                        f"Sortie ReflectionAgent invalide : {exc}",
                        source_ref=ctx.claim_id,
                    ) from exc
                validation_retries += 1
                messages.append({"role": "assistant", "content": response.content})
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            f"Sortie JSON invalide ({exc}). Corrige uniquement le JSON pour "
                            "respecter le schéma ReflectionOutput."
                        ),
                    }
                )

