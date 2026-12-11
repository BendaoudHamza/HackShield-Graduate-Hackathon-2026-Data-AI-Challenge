"""Configuration et ré-exports des contrats partagés pour ReflectionAgent (propriété Yassir)."""

from pydantic import BaseModel, ConfigDict, Field

from vericlaim.schemas.agent_contracts import (
    CorrectionOperation,
    CorrectionTargetType,
    CorrectionValue,
    EditableFieldName,
    FindingEditableField,
    ReflectionCorrection,
    ReflectionCritique,
    ReflectionDecision,
    ReflectionFinding,
    ReflectionInput,
    ReflectionIssueCategory,
    ReflectionOutput,
    RelevanceEditableField,
)


class ReflectionConfig(BaseModel):
    """Paramètres d'exécution locaux du ReflectionAgent."""

    model_config = ConfigDict(extra="forbid")

    strict_mode: bool = True
    max_validation_retries: int = Field(default=0, ge=0)


__all__ = [
    "CorrectionOperation",
    "CorrectionTargetType",
    "CorrectionValue",
    "EditableFieldName",
    "FindingEditableField",
    "ReflectionConfig",
    "ReflectionCorrection",
    "ReflectionCritique",
    "ReflectionDecision",
    "ReflectionFinding",
    "ReflectionInput",
    "ReflectionIssueCategory",
    "ReflectionOutput",
    "RelevanceEditableField",
]
