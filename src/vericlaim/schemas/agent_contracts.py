"""Contrats Pydantic partagés et gelés pour l'architecture multi-agent (patron Reflection)."""

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from vericlaim.schemas.analysis import (
    AgentExecutionMetrics,
    ConsistencyAnalysisResult,
    ConsistencyFinding,
    EvidenceRelevance,
    IncidentCategory,
)
from vericlaim.schemas.claim import NormalizedClaim
from vericlaim.schemas.evidence import EvidenceStore, NonEmptyStr

_EVIDENCE_ID_RE = re.compile(r"^ev-[a-z0-9-]+$")

ReflectionDecision = Literal["approved", "corrected", "rejected"]

ReflectionIssueCategory = Literal[
    "unsupported_conclusion",
    "missing_contradiction",
    "irrelevant_evidence",
    "invalid_evidence_reference",
    "insufficient_evidence",
    "other",
]


class ReflectionCritique(BaseModel):
    """Observation structurée émise par le ReflectionAgent lors de sa revue."""

    model_config = ConfigDict(extra="forbid")

    category: ReflectionIssueCategory
    severity: Literal["info", "warning", "error"]
    message: NonEmptyStr
    evidence_ids: list[str] = Field(default_factory=list)

    @field_validator("evidence_ids")
    @classmethod
    def _validate_evidence_id_format(cls, value: list[str]) -> list[str]:
        for item in value:
            if not _EVIDENCE_ID_RE.match(item):
                raise ValueError(f"Format evidence_id invalide : {item!r}")
        return value


class AgentExecutionContext(BaseModel):
    """Contexte partagé immuable contenant le dossier, l'EvidenceStore et les résultats d'outils."""

    model_config = ConfigDict(extra="forbid")

    claim_id: NonEmptyStr
    claim: NormalizedClaim
    evidence_store: EvidenceStore
    tool_results: dict[str, dict[str, Any]] = Field(default_factory=dict)
    tool_calls_used: list[str] = Field(default_factory=list)
    precomputed: bool = True
    task_instructions: str = ""

    @model_validator(mode="after")
    def _validate_claim_ids_match(self) -> "AgentExecutionContext":
        if self.claim.claim_id != self.claim_id or self.evidence_store.claim_id != self.claim_id:
            raise ValueError(
                "Incohérence de claim_id dans AgentExecutionContext : "
                f"context={self.claim_id}, claim={self.claim.claim_id}, "
                f"store={self.evidence_store.claim_id}."
            )
        return self


class GeneratorInput(BaseModel):
    """Entrée normalisée reçue par le GeneratorAgent."""

    model_config = ConfigDict(extra="forbid")

    context: AgentExecutionContext


class GeneratorOutput(BaseModel):
    """Sortie structurée produite par le GeneratorAgent (avant réflexion et validation finale)."""

    model_config = ConfigDict(extra="forbid")

    claim_id: NonEmptyStr
    incident_category: IncidentCategory
    relevance_assessments: list[EvidenceRelevance]
    consistency_findings: list[ConsistencyFinding]
    limitations: list[str] = Field(default_factory=list)
    metrics: AgentExecutionMetrics | None = None


class ReflectionInput(BaseModel):
    """Entrée reçue par le ReflectionAgent : contexte figé + proposition initiale du générateur."""

    model_config = ConfigDict(extra="forbid")

    context: AgentExecutionContext
    generator_output: GeneratorOutput

    @model_validator(mode="after")
    def _validate_matching_claim_id(self) -> "ReflectionInput":
        if self.generator_output.claim_id != self.context.claim_id:
            raise ValueError(
                "Incohérence de claim_id dans ReflectionInput : "
                f"context={self.context.claim_id}, generator_output={self.generator_output.claim_id}."
            )
        return self


class ReflectionOutput(BaseModel):
    """Décision critique produite par le ReflectionAgent sans ré-exécuter les outils."""

    model_config = ConfigDict(extra="forbid")

    claim_id: NonEmptyStr
    decision: ReflectionDecision
    justification: NonEmptyStr
    critiques: list[ReflectionCritique] = Field(default_factory=list)
    corrected_output: GeneratorOutput | None = None
    requires_human_review: bool = False
    metrics: AgentExecutionMetrics | None = None

    @model_validator(mode="after")
    def _validate_decision_consistency(self) -> "ReflectionOutput":
        if self.decision == "corrected":
            if self.corrected_output is None:
                raise ValueError("Une décision 'corrected' doit fournir corrected_output.")
            if self.corrected_output.claim_id != self.claim_id:
                raise ValueError(
                    "corrected_output.claim_id doit correspondre à ReflectionOutput.claim_id."
                )
        elif self.decision == "approved":
            if self.corrected_output is not None:
                raise ValueError("Une décision 'approved' ne doit pas fournir corrected_output.")
        elif self.decision == "rejected":
            if not self.requires_human_review:
                raise ValueError("Une décision 'rejected' doit imposer requires_human_review=True.")
        return self


class FinalAnalysisResult(BaseModel):
    """Résultat final validé produit par l'AgentOrchestrator après validation déterministe."""

    model_config = ConfigDict(extra="forbid")

    claim_id: NonEmptyStr
    analysis: ConsistencyAnalysisResult
    generator_output: GeneratorOutput
    reflection_output: ReflectionOutput
    reflection_decision: ReflectionDecision
    requires_human_review: bool = False
    validation_passed: bool = True
    validation_errors: list[str] = Field(default_factory=list)
    total_metrics: AgentExecutionMetrics

