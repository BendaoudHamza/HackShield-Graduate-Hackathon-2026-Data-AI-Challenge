"""Future voice input for the chat assistant: not implemented, and no microphone button is shown.

The plan: a local speech-to-text model turns a recording into text, and that text goes through
exactly the same parsers and confirmations as typed text (the transcript stays the client's words).
"""

from pathlib import Path


def transcribe(audio_path: str | Path) -> str:
    """Speech to text for a recorded answer. Not available in this prototype."""
    raise NotImplementedError("Voice input is planned, not built: the chat accepts typed text only.")
