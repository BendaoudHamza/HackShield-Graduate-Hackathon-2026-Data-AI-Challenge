"""Configuration et ré-exports des contrats partagés pour ReflectionAgent (propriété Yassir)."""

from pydantic import BaseModel, ConfigDict, Field

from vericlaim.schemas.agent_contracts import (
    ReflectionCritique,
    ReflectionDecision,
    ReflectionInput,
    ReflectionOutput,
)


class ReflectionConfig(BaseModel):
    """Paramètres d'exécution locaux du ReflectionAgent."""

    model_config = ConfigDict(extra="forbid")

    strict_mode: bool = True
    max_validation_retries: int = Field(default=0, ge=0)


__all__ = [
    "ReflectionConfig",
    "ReflectionCritique",
    "ReflectionDecision",
    "ReflectionInput",
    "ReflectionOutput",
]

