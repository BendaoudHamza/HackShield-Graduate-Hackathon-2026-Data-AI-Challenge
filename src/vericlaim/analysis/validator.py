"""Couche de validation stricte des sorties de l'EvidenceAnalysisAgent."""

import json
import logging
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from vericlaim.schemas.analysis import (
    ConsistencyAnalysisResult,
    ConsistencyCheckName,
    ConsistencyFinding,
    ConsistencyFindingOutcome,
    EvidenceDomain,
    EvidenceRelevance,
    IncidentCategory,
    RelevanceStatus,
)
from vericlaim.schemas.claim import IngestionError
from vericlaim.schemas.evidence import (
    ConsistencyReport,
    ConsistencyStatus,
    EvidenceStore,
    NonEmptyStr,
)

logger = logging.getLogger(__name__)


class AgentOutputValidationError(IngestionError):
    """Erreur explicite et journalisée lorsqu'une sortie LLM viole le contrat."""


class RawRelevanceAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evidence_id: str = Field(pattern=r"^ev-[a-z0-9-]+$")
    status: RelevanceStatus
    reason: NonEmptyStr
    evidence_domain: EvidenceDomain = "unknown"


class RawConsistencyFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    check: ConsistencyCheckName
    outcome: ConsistencyFindingOutcome
    message: NonEmptyStr
    evidence_ids: list[str] = Field(default_factory=list)
    excluded_evidence_ids: list[str] = Field(default_factory=list)


class RawAgentOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    incident_category: IncidentCategory
    relevance_assessments: list[RawRelevanceAssessment]
    consistency_findings: list[RawConsistencyFinding]
    limitations: list[str] = Field(default_factory=list)


def _strip_markdown_json_fence(raw_content: str) -> str:
    text = raw_content.strip()
    if text.startswith("```") and text.endswith("```"):
        lines = text.splitlines()
        if len(lines) >= 2 and lines[-1].strip() == "```":
            return "\n".join(lines[1:-1]).strip()
    return text


def _reject(error_code: str, message: str, claim_id: str) -> AgentOutputValidationError:
    logger.warning("[%s] Sortie EvidenceAnalysisAgent rejetée (%s) : %s", error_code, claim_id, message)
    return AgentOutputValidationError(error_code, message, source_ref=claim_id)  # type: ignore[arg-type]


def validate_agent_output(
    raw_content: str,
    *,
    store: EvidenceStore,
    tool_calls_used: list[str] | None = None,
) -> ConsistencyAnalysisResult:
    """Valide strictement la réponse JSON du LLM contre le contrat et l'EvidenceStore."""
    claim_id = store.claim_id

    # 1. JSON valide
    cleaned_content = _strip_markdown_json_fence(raw_content) if isinstance(raw_content, str) else raw_content
    try:
        parsed: Any = json.loads(cleaned_content)
    except (json.JSONDecodeError, TypeError) as exc:
        raise _reject("extraction_failed", f"JSON LLM invalide : {exc}", claim_id) from exc
    if not isinstance(parsed, dict):
        raise _reject("extraction_failed", "La sortie LLM doit être un objet JSON.", claim_id)

    # 2. Validation Pydantic stricte (rejette tout champ interdit : fraud_score, decision, etc.)
    try:
        raw_output = RawAgentOutput.model_validate(parsed)
    except ValidationError as exc:
        raise _reject("extraction_failed", f"Schéma de sortie LLM invalide : {exc}", claim_id) from exc

    # 3. Vérification de l'existence de chaque evidence_id et couverture complète des preuves
    ev_by_id = {ev.evidence_id: ev for ev in store.evidences}
    valid_ids = set(ev_by_id.keys())
    seen_relevance_ids: set[str] = set()
    for rel in raw_output.relevance_assessments:
        if rel.evidence_id not in valid_ids:
            raise _reject(
                "citation_invalid",
                f"Identifiant de preuve inexistant dans relevance_assessments : {rel.evidence_id}",
                claim_id,
            )
        if rel.evidence_id in seen_relevance_ids:
            raise _reject(
                "extraction_failed",
                f"Doublon d'évaluation de pertinence pour {rel.evidence_id}.",
                claim_id,
            )
        seen_relevance_ids.add(rel.evidence_id)

    missing_relevance = valid_ids - seen_relevance_ids
    if missing_relevance:
        raise _reject(
            "extraction_failed",
            f"Preuves sans évaluation de pertinence : {sorted(missing_relevance)}",
            claim_id,
        )

    rel_map = {
        rel.evidence_id: EvidenceRelevance(
            evidence_id=rel.evidence_id,
            status=rel.status,
            reason=rel.reason,
            evidence_domain=rel.evidence_domain,
        )
        for rel in raw_output.relevance_assessments
    }

    # 4 & 5 & 6. Vérification des findings, citations et invariants métier
    findings: list[ConsistencyFinding] = []
    for f in raw_output.consistency_findings:
        for eid in f.evidence_ids:
            if eid not in valid_ids:
                raise _reject(
                    "citation_invalid",
                    f"Identifiant de preuve inexistant cité dans {f.check} : {eid}",
                    claim_id,
                )
        for eid in f.excluded_evidence_ids:
            if eid not in valid_ids:
                raise _reject(
                    "citation_invalid",
                    f"Identifiant de preuve exclu inexistant dans {f.check} : {eid}",
                    claim_id,
                )

        if f.outcome == "ambiguous":
            not_app = [eid for eid in f.evidence_ids if rel_map[eid].status == "not_applicable"]
            if not_app:
                raise _reject(
                    "extraction_failed",
                    f"Des preuves not_applicable ne peuvent pas produire d'ambiguïté ({f.check}) : {not_app}",
                    claim_id,
                )

        if f.outcome == "inconsistent":
            if not f.evidence_ids:
                raise _reject(
                    "extraction_failed",
                    f"Une contradiction ({f.check}) doit citer au moins un evidence_id.",
                    claim_id,
                )
            non_relevant = [eid for eid in f.evidence_ids if rel_map[eid].status != "relevant"]
            if non_relevant:
                raise _reject(
                    "extraction_failed",
                    f"Des preuves non pertinentes ou incertaines ne peuvent pas produire "
                    f"une contradiction ({f.check}) : {non_relevant}",
                    claim_id,
                )
            if f.check == "declared_vs_visual_damage":
                cited_images = [
                    ev_by_id[eid] for eid in f.evidence_ids if ev_by_id[eid].source_type == "image"
                ]
                if cited_images and all(
                    ev.attributes.get("damage_detected") is False for ev in cited_images
                ):
                    raise _reject(
                        "extraction_failed",
                        "Une image sans dommage détecté (damage_detected=false) ne prouve pas "
                        "une contradiction visuelle (declared_vs_visual_damage='inconsistent') ; "
                        "utilisez 'ambiguous'.",
                        claim_id,
                    )

        if f.outcome == "consistent" and f.check != "evidence_sufficiency" and not f.evidence_ids:
            raise _reject(
                "extraction_failed",
                f"Le contrôle {f.check} marqué consistent doit citer ses preuves justificatives.",
                claim_id,
            )

        findings.append(
            ConsistencyFinding(
                check=f.check,
                outcome=f.outcome,
                message=f.message,
                evidence_ids=list(f.evidence_ids),
                excluded_evidence_ids=list(f.excluded_evidence_ids),
            )
        )

    # Conservation intégrale des preuves d'origine et enrichissement non destructif de attributes
    annotated_evidences = [
        ev.model_copy(
            update={
                "attributes": {
                    **ev.attributes,
                    "relevance_status": rel_map[ev.evidence_id].status,
                    "relevance_reason": rel_map[ev.evidence_id].reason,
                }
            }
        )
        for ev in store.evidences
    ]

    status: ConsistencyStatus
    if any(f.outcome == "inconsistent" for f in findings):
        status = "inconsistent"
    elif any(f.outcome == "ambiguous" for f in findings):
        status = "ambiguous"
    else:
        status = "consistent"

    issues: list[str] = []
    for f in findings:
        if f.outcome in ("inconsistent", "ambiguous") and f.message not in issues:
            issues.append(f.message)

    updated_store = EvidenceStore(
        claim_id=store.claim_id,
        domain=store.domain,
        evidences=annotated_evidences,
        fraud=store.fraud.model_copy(deep=True),
        consistency=ConsistencyReport(status=status, issues=issues),
    )

    return ConsistencyAnalysisResult(
        claim_id=store.claim_id,
        incident_category=raw_output.incident_category,
        relevance=[rel_map[ev.evidence_id] for ev in store.evidences],
        findings=findings,
        evidence_store=updated_store,
        limitations=list(raw_output.limitations),
        tool_calls_used=list(tool_calls_used or []),
        analysis_mode="hybrid_agent",
    )
