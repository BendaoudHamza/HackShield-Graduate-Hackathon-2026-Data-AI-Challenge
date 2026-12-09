"""Groq chat-completion provider."""

import os

from groq import Groq


DEFAULT_MODEL = "llama-3.1-8b-instant"
ALLOWED_MODELS = ["llama-3.1-8b-instant"]


class GroqProvider:
    """Send text prompts to a Groq chat-completions model."""

    def __init__(
        self,
        model: str | None = None,
        sys_prompt: str | None = None,
        api_key: str | None = None,
    ) -> None:
        """Create a provider using explicit settings or environment variables.

        The API key is read from ``LLM_API_KEY`` when not supplied. The model
        is read from ``LLM_TEXT_MODEL`` or ``LLM_MODEL`` and falls back to
        ``DEFAULT_MODEL``.
        """
        resolved_api_key = (
            os.getenv("LLM_API_KEY") if api_key is None else api_key
        )
        if not resolved_api_key:
            raise ValueError(
                "Groq API key is required; set LLM_API_KEY or pass api_key."
            )

        self.model = (
            model
            or os.getenv("LLM_TEXT_MODEL")
            or os.getenv("LLM_MODEL")
            or DEFAULT_MODEL
        )
        if self.model not in ALLOWED_MODELS:
            raise ValueError(
                f"Unsupported Groq model {self.model!r}. "
                f"Allowed models: {', '.join(ALLOWED_MODELS)}."
            )

        self.sys_prompt = sys_prompt
        self.client = Groq(api_key=resolved_api_key)

    def send(self, msg: str) -> str:
        """Send a user message and return the model's text response."""
        if not isinstance(msg, str) or not msg.strip():
            raise ValueError("Message must be a non-empty string.")

        messages = []
        if self.sys_prompt:
            messages.append({"role": "system", "content": self.sys_prompt})
        messages.append({"role": "user", "content": msg})

        response = self.client.chat.completions.create(
            model=self.model,
            messages=messages,
        )
        if not response.choices:
            raise RuntimeError("Groq returned no text content.")

        content = response.choices[0].message.content
        if not content:
            raise RuntimeError("Groq returned no text content.")

        return content
