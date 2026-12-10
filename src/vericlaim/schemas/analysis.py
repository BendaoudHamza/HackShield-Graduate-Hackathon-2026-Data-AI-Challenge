"""Modèles Pydantic pour l'analyse de pertinence et de cohérence des preuves."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from vericlaim.schemas.evidence import EvidenceStore, NonEmptyStr

RelevanceStatus = Literal["relevant", "not_applicable", "uncertain"]

IncidentCategory = Literal["collision", "mechanical_failure", "other", "unknown"]

EvidenceDomain = Literal[
    "claim_declaration",
    "policy",
    "bodywork_repair",
    "mechanical_repair",
    "bodywork_visual",
    "audio_statement",
    "unknown",
]

ConsistencyCheckName = Literal[
    "incident_vs_document_date",
    "declared_vs_estimate_amount",
    "incident_vs_estimate_damage",
    "declared_vs_visual_damage",
    "evidence_sufficiency",
]

ConsistencyFindingOutcome = Literal["consistent", "ambiguous", "inconsistent", "skipped"]


class EvidenceRelevance(BaseModel):
    """Statut de pertinence d'une preuve, distinct de la cohérence et de la fraude."""

    model_config = ConfigDict(extra="forbid")

    evidence_id: str = Field(pattern=r"^ev-[a-z0-9-]+$")
    status: RelevanceStatus
    reason: NonEmptyStr
    evidence_domain: EvidenceDomain


class ConsistencyFinding(BaseModel):
    """Résultat d'un contrôle de cohérence entre preuves pertinentes."""

    model_config = ConfigDict(extra="forbid")

    check: ConsistencyCheckName
    outcome: ConsistencyFindingOutcome
    message: NonEmptyStr
    evidence_ids: list[str] = Field(default_factory=list)
    excluded_evidence_ids: list[str] = Field(default_factory=list)


class AgentExecutionMetrics(BaseModel):
    """Métriques observables d'une exécution de l'EvidenceAnalysisAgent."""

    model_config = ConfigDict(extra="forbid")

    llm_calls: int = 0
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    latency_ms: float = 0.0
    http_429_count: int = 0
    rate_limit_retries: int = 0
    validation_retries: int = 0
    tool_calls_total: int = 0
    parallel_tool_calls: int = 0
    cache_hits: int = 0
    tool_execution_ms: float = 0.0
    context_chars: int = 0


class ConsistencyAnalysisResult(BaseModel):
    """Résultat complet de l'analyse de pertinence et de cohérence sur un EvidenceStore."""

    model_config = ConfigDict(extra="forbid")

    claim_id: NonEmptyStr
    incident_category: IncidentCategory
    relevance: list[EvidenceRelevance]
    findings: list[ConsistencyFinding]
    evidence_store: EvidenceStore
    limitations: list[str] = Field(default_factory=list)
    tool_calls_used: list[str] = Field(default_factory=list)
    analysis_mode: Literal["deterministic", "hybrid_agent"] = "deterministic"
    metrics: AgentExecutionMetrics | None = None

    def relevance_by_id(self) -> dict[str, EvidenceRelevance]:
        return {item.evidence_id: item for item in self.relevance}
