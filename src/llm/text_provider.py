"""Text-modality analysis using LiteLLM and Groq."""

import os

from litellm import completion

from src.llm.common import parse_evidence_candidates, response_text
from src.prompts import get_text_modality_sys_prompt
from src.schemas import EvidenceCandidate

DEFAULT_MODEL = "groq/llama-3.1-8b-instant"
ALLOWED_MODELS = (
    "groq/llama-3.1-8b-instant",
    "groq/llama-3.3-70b-versatile",
)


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
        self, text: str, source_ref: str = "claim text"
    ) -> list[EvidenceCandidate]:
        """Analyze text and return validated, source-grounded evidence."""
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Text to analyze must be a non-empty string.")

        response = completion(
            model=self.model,
            api_key=self.api_key,
            messages=[
                {"role": "system", "content": self.sys_prompt},
                {
                    "role": "user",
                    "content": (
                        f"Source: {source_ref}\n"
                        "Extract relevant facts and possible contradictions "
                        "from this claim material. Do not decide coverage or "
                        "whether fraud occurred.\n\n"
                        f"{text}"
                    ),
                },
            ],
        )
        return parse_evidence_candidates(response_text(response))
