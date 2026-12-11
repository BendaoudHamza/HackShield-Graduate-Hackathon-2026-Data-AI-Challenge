"""Capability-based routing independent from claim identifiers."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from backend.providers.openai.config import OpenAISettings


class OpenAITask(StrEnum):
    STRUCTURED_EXTRACTION = "structured_extraction"
    CONTRACT_SYNTHESIS = "contract_synthesis"
    CLAIM_DECISION = "claim_decision"
    VISION_ANALYSIS = "vision_analysis"
    COMPLEX_ESCALATION = "complex_escalation"
    EMBEDDING = "embedding"
    TRANSCRIPTION = "transcription"
    DIARIZATION = "diarization"
    MODERATION = "moderation"


class ModelRoute(BaseModel):
    model_config = ConfigDict(frozen=True)

    task: OpenAITask
    model: str
    reasoning_effort: str | None = None
    reason: str


class OpenAIModelRouter:
    def __init__(self, settings: OpenAISettings):
        self.settings = settings

    def route(self, task: OpenAITask) -> ModelRoute:
        routes = {
            OpenAITask.STRUCTURED_EXTRACTION: ModelRoute(task=task, model=self.settings.model_fast, reasoning_effort="none", reason="focused low-cost structured extraction"),
            OpenAITask.CONTRACT_SYNTHESIS: ModelRoute(task=task, model=self.settings.model_balanced, reasoning_effort="low", reason="balanced contract reasoning"),
            OpenAITask.CLAIM_DECISION: ModelRoute(task=task, model=self.settings.model_balanced, reasoning_effort="medium", reason="balanced evidence-grounded decision"),
            OpenAITask.VISION_ANALYSIS: ModelRoute(task=task, model=self.settings.model_vision, reasoning_effort="low", reason="visual reasoning model"),
            OpenAITask.COMPLEX_ESCALATION: ModelRoute(task=task, model=self.settings.model_complex, reasoning_effort="high", reason="explicit complex-case escalation only"),
            OpenAITask.EMBEDDING: ModelRoute(task=task, model=self.settings.embedding_model, reason="economical semantic retrieval"),
            OpenAITask.TRANSCRIPTION: ModelRoute(task=task, model=self.settings.transcription_model, reason="recommended file transcription model"),
            OpenAITask.DIARIZATION: ModelRoute(task=task, model=self.settings.diarization_model, reason="explicit legacy diarization capability"),
            OpenAITask.MODERATION: ModelRoute(task=task, model=self.settings.moderation_model, reason="free multimodal moderation endpoint"),
        }
        return routes[task]
