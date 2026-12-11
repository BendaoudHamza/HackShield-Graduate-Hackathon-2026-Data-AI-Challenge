"""Generate the synthetic French voice statement used in tests and the demo.

Usage: ``python scripts/generate_voice_sample.py`` (requires gTTS, dev extra).
The audio is synthetic; no personal data.
"""

from __future__ import annotations

from pathlib import Path

from gtts import gTTS

TEXT = (
    "Bonjour, je declare un sinistre le 17 novembre 2026. Un choc lateral sur "
    "la portiere avant gauche. Le montant est de 1850 euros."
)

OUTPUTS = (
    Path("tests/fixtures/voice-statement.mp3"),
    Path("data/sample-voice-claim/voice-statement.mp3"),
)


def main() -> int:
    for output in OUTPUTS:
        output.parent.mkdir(parents=True, exist_ok=True)
        gTTS(text=TEXT, lang="fr").save(str(output))
        print(f"voice sample written to {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
