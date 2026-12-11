"""Text-modality analysis using LiteLLM with Groq or OpenRouter."""

import os

from litellm import completion

from src.llm.common import parse_evidence_candidate, response_text
from src.prompts import get_text_modality_sys_prompt
from src.schemas import EvidenceCandidate, SourceType

DEFAULT_MODEL = "groq/openai/gpt-oss-20b"
ALLOWED_MODELS = ("groq/openai/gpt-oss-20b",)
DEFAULT_OPENROUTER_MODEL = "openrouter/openai/gpt-oss-20b"


class TextAnalyzer:
    """Extract relevant facts and inconsistencies from claim text."""

    def __init__(
        self,
        model: str | None = None,
        sys_prompt: str | None = None,
        api_key: str | None = None,
    ) -> None:
        """Configure the text model and its Groq API key."""
        self.model = model or os.getenv("TEXT_MODEL") or DEFAULT_MODEL
        if self.model not in ALLOWED_MODELS:
            raise ValueError(
                f"Unsupported text model {self.model!r}. "
                f"Allowed models: {', '.join(ALLOWED_MODELS)}."
            )

        self.api_key = os.getenv("GROQ_API_KEY") if api_key is None else api_key
        if not self.api_key:
            raise ValueError(
                "Groq API key is required; set GROQ_API_KEY or pass api_key."
            )

        self.sys_prompt = sys_prompt or get_text_modality_sys_prompt()

    def analyze(
        self,
        text: str,
        source_ref: str = "claim text",
        *,
        source_type: SourceType,
    ) -> EvidenceCandidate | None:
        """Analyze text and return validated, source-grounded evidence."""
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Text to analyze must be a non-empty string.")

        user_message = (
            f"Source type: {source_type}\n"
            f"Source reference: {source_ref}\n\n"
            "Source text:\n"
            f"{text}"
        )
        return parse_evidence_candidate(self.complete(user_message))

    def complete(self, user_message: str) -> str:
        """Return the raw text completion using this instance's system prompt."""
        if not user_message.strip():
            raise ValueError("The user message must be a non-empty string.")

        response = completion(
            model=self.model,
            api_key=self.api_key,
            num_retries=3,
            messages=[
                {"role": "system", "content": self.sys_prompt},
                {"role": "user", "content": user_message},
            ],
        )
        return response_text(response)


class OpenRouterTextAnalyzer(TextAnalyzer):
    """Text analyzer routed through OpenRouter instead of Groq."""

    def __init__(
        self,
        model: str | None = None,
        sys_prompt: str | None = None,
        api_key: str | None = None,
    ) -> None:
        self.model = (
            model
            or os.getenv("OPENROUTER_MODEL")
            or DEFAULT_OPENROUTER_MODEL
        )
        if not self.model.startswith("openrouter/"):
            self.model = f"openrouter/{self.model}"

        self.api_key = (
            os.getenv("OPENROUTER_API_KEY") if api_key is None else api_key
        )
        if not self.api_key:
            raise ValueError(
                "OpenRouter API key is required; set OPENROUTER_API_KEY or "
                "pass api_key."
            )

        self.sys_prompt = sys_prompt or get_text_modality_sys_prompt()
