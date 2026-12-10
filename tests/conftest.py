"""Shared fixtures. Tests never modify repo data: anything mutable is copied to tmp_path."""

import hashlib
import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from vericlaim.chat import voice
from vericlaim.config import (
    ATTACHMENT_ROOTS_ENV,
    REPO_ROOT,
    SAMPLE_CLAIM,
    SYNTHETIC_CLAIMS,
    SYNTHETIC_POLICIES,
)
from vericlaim.intake import load_claim
from vericlaim.models import ClaimInput

SYN_IDS = ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"]
DEMO_AUDIO = REPO_ROOT / "data" / "demo-audio"
CLIPS = json.loads((DEMO_AUDIO / "clips.json").read_text(encoding="utf-8"))
# By file name and by content (the API transcribes uploads from a temporary file with another name).
CLIP_TEXT = {c["file"]: c for c in CLIPS} | {
    hashlib.sha256((DEMO_AUDIO / c["file"]).read_bytes()).hexdigest(): c for c in CLIPS
}


def fake_transcribe(
    audio_path: str | Path, lang: str | None = None, use_cache: bool = True
) -> dict[str, Any]:
    """A perfect, instant transcriber: the demo clips' scripted text, one confident segment.

    Tests use it instead of faster-whisper (slow, optional, not installed in CI); the real model is
    only used by tests marked `real_whisper`.
    """
    path = Path(audio_path)
    clip = CLIP_TEXT.get(path.name) or CLIP_TEXT.get(hashlib.sha256(path.read_bytes()).hexdigest())
    clip = clip or {"text": "Bonjour, je déclare un sinistre.", "lang": "fr"}
    return {
        "text": clip["text"],
        "language": lang or clip["lang"],
        "duration_s": 8.0,
        "segments": [
            {"start": 0.0, "end": 8.0, "text": clip["text"], "avg_logprob": -0.2, "no_speech_prob": 0.01}
        ],
        "transcribe_s": 0.0,
        "method": "fake_transcriber_tests",
    }


@pytest.fixture(autouse=True)
def _fake_voice(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Every test gets the fake transcriber unless it is marked `real_whisper`."""
    if request.node.get_closest_marker("real_whisper"):
        return
    monkeypatch.delenv(voice.VOICE_ENV, raising=False)
    monkeypatch.setattr(voice, "transcribe", fake_transcribe)
    monkeypatch.setattr(voice, "available", lambda: True)


@pytest.fixture
def sample_claim() -> ClaimInput:
    """The format A demo claim."""
    result = load_claim(SAMPLE_CLAIM)
    assert result.claim is not None
    return result.claim


@pytest.fixture
def syn_claim() -> Callable[[str], ClaimInput]:
    """Loader for format B synthetic claims by id."""

    def _load(claim_id: str) -> ClaimInput:
        result = load_claim(SYNTHETIC_CLAIMS, claim_id=claim_id)
        assert result.claim is not None, result.errors
        return result.claim

    return _load


@pytest.fixture
def sample_dir_copy(tmp_path: Path) -> Path:
    """A writable copy of data/sample-claim."""
    dst = tmp_path / "sample-claim"
    shutil.copytree(SAMPLE_CLAIM.parent, dst)
    return dst


@pytest.fixture
def synthetic_copy(tmp_path: Path, sample_dir_copy: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A writable copy of the synthetic dataset next to the sample-claim copy (keeps ../ paths valid).

    The sample-claim copy replaces data/sample-claim as the allowed attachment root, as the real
    dataset's "../sample-claim/..." paths point into the repository's data/sample-claim.
    """
    monkeypatch.setenv(ATTACHMENT_ROOTS_ENV, str(sample_dir_copy))
    dst = tmp_path / "synthetic-dataset"
    dst.mkdir()
    shutil.copy2(SYNTHETIC_CLAIMS, dst / "claims.json")
    shutil.copy2(SYNTHETIC_POLICIES, dst / "policies.json")
    return dst


def make_pdf(lines: list[str]) -> bytes:
    """Build a minimal one-page PDF with a Helvetica text layer (one line per entry)."""

    def esc(s: str) -> str:
        return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    content = "BT /F1 12 Tf 16 TL 72 720 Td " + " ".join(f"({esc(line)}) Tj T*" for line in lines) + " ET"
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        "/Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(content)} >>\nstream\n{content}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = b"%PDF-1.4\n"
    offsets = []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{obj}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{off:010d} 00000 n \n" for off in offsets).encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out
