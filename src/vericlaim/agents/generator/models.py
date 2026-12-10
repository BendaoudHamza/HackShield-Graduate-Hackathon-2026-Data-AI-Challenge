"""Configuration et ré-exports des contrats partagés pour GeneratorAgent (propriété Yassir)."""

from pydantic import BaseModel, ConfigDict, Field

from vericlaim.schemas.agent_contracts import GeneratorInput, GeneratorOutput


class GeneratorConfig(BaseModel):
    """Paramètres d'exécution locaux du GeneratorAgent."""

    model_config = ConfigDict(extra="forbid")

    max_validation_retries: int = Field(default=0, ge=0)


__all__ = ["GeneratorConfig", "GeneratorInput", "GeneratorOutput"]

