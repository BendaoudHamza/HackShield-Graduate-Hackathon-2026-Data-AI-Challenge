"""Audit page wording for the audio agent: neutral when a claim has no recording, a warning only when a
recording was attached but could not be used."""

from pathlib import Path

import pytest

from vericlaim.chat import voice
from vericlaim.config import REPO_ROOT
from vericlaim.orchestrator import run_claim

AUDIT = (REPO_ROOT / "web" / "src" / "pages" / "AuditClaim.tsx").read_text(encoding="utf-8")
AUDIO_CLAIMS = REPO_ROOT / "data" / "demo-audio" / "claims.json"
SYN_CLAIMS = REPO_ROOT / "data" / "synthetic-dataset" / "claims.json"


def test_no_recording_is_said_neutrally_with_a_link_to_a_voice_claim() -> None:
    assert "Ready — no voice statement in this claim" in AUDIT
    assert (
        "See a claim with a voice statement ({VOICE_DEMO})" in AUDIT and "VOICE_DEMO = 'PHO-AUD-001'" in AUDIT
    )
    # the trace line of a claim without a recording gets the neutral icon, not the warning one
    assert "noVoice(s.name, s.status) ? (\n                        <CircleDash" in AUDIT


def test_a_claim_without_audio_skips_the_audio_agent() -> None:
    res = run_claim(SYN_CLAIMS, claim_id="CLM-SYN-001", out_root=None)
    audio = next(a for a in res.trace["agents"] if a["agent"] == "audio")
    assert (audio["status"], audio["detail"]) == ("skipped", "no voice statement")


def test_an_attached_recording_that_cannot_be_transcribed_is_flagged(monkeypatch: pytest.MonkeyPatch) -> None:
    """What the page's warning reads: a quality evidence "unavailable" (or "low") from the audio agent."""
    monkeypatch.setattr(voice, "available", lambda: False)
    res = run_claim(AUDIO_CLAIMS, claim_id="PHO-AUD-001", out_root=None)
    audio = [e for e in res.store.evidences if e.evidence_id.startswith("ev-audio-")]
    assert audio and {e.attributes.get("audio_quality") for e in audio} == {"unavailable"}
    assert (
        "voiceFailed(r.store.evidences)" in AUDIT
        and "AUDIO_FAILED = new Set(['low', 'unavailable'])" in AUDIT
    )


def test_the_voice_demo_claim_exists() -> None:
    assert Path(AUDIO_CLAIMS).is_file() and "PHO-AUD-001" in AUDIO_CLAIMS.read_text(encoding="utf-8")
