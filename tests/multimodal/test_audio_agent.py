"""AudioAgent: timestamped transcription and explicitly spoken facts only.

The transcription call is replaced by fakes: these tests never call a paid API.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from backend.multimodal.agents import AudioAgent
from backend.multimodal.audio import agent as audio_agent
from backend.multimodal.audio.transcribe import Segment, Transcript, wav_duration_s

from .conftest import SAMPLE, run_agent

WAV = Path(__file__).parent / "fixtures" / "declaration-vocale-synthetique.wav"
FORBIDDEN = ("emotion", "émotion", "stress", "mensonge", "lie", "deception", "credib", "crédib", "nervous", "nerveu", "tone", "hesit", "hésit")


def fake(segments: list[tuple[float, float, str]], timestamps: bool = True):
    segs = [Segment(a, b, t, -0.2) for a, b, t in segments]

    def _transcribe(path, filename, usage):
        usage.llm_calls += 1
        usage.model = "fake-transcribe"
        return Transcript(text=" ".join(s.text for s in segs), model="fake-transcribe", language_code="fr",
                          duration_s=segments[-1][1], segments=segs if timestamps else [], timestamps=timestamps)

    return _transcribe


DECLARATION = [
    (0.0, 7.0, "Bonjour. Ceci est une déclaration de sinistre fictive."),
    (7.0, 12.4, "L'accident a eu lieu le 17 novembre 2026, sur un parking."),
    (12.4, 17.0, "J'ai heurté un poteau avec la portière avant gauche."),
    (17.0, 21.0, "Le garage estime les réparations à 1850 euros."),
]


def ev(result, suffix):
    return next(e for e in result.evidences if e.evidence_id.endswith(suffix))


def test_fixture_is_a_real_wav():
    assert WAV.exists() and wav_duration_s(WAV) == pytest.approx(21.59, abs=0.05)


def test_without_configuration_the_agent_abstains():
    r = run_agent(AudioAgent, WAV, media_type="audio").result
    assert r.status == "failure" and not r.evidences
    assert r.errors[0].code == "provider_unavailable"


def test_transcript_and_explicit_facts_are_cited_at_their_timestamp(monkeypatch):
    monkeypatch.setattr(audio_agent, "transcribe", fake(DECLARATION))
    r = run_agent(AudioAgent, WAV, media_type="audio").result
    assert r.status == "success" and not r.errors
    t = ev(r, "-transcript")
    assert t.source_type == "audio" and t.source_ref == "declaration-vocale-synthetique.wav#t=0.00,21.00"
    assert t.attributes["language_code"] == "fr" and t.attributes["end_ms"] == 21000
    assert "1850 euros" in t.attributes["transcript"]
    d = ev(r, "-incident-date")
    assert d.source_ref.endswith("#t=7.00,12.40") and d.attributes["incident_date"] == "2026-11-17"
    assert d.attributes["start_ms"] == 7000 and "17 novembre 2026" in d.attributes["transcript"]
    a = ev(r, "-amount")
    assert a.source_ref.endswith("#t=17.00,21.00") and a.attributes["amount_eur"] == 1850.0
    assert a.claim == "La déclaration vocale énonce un montant de 1 850,00 €."


def test_several_different_amounts_make_the_agent_abstain_on_the_amount(monkeypatch):
    segments = DECLARATION[:3] + [(17.0, 21.0, "Le garage dit 1850 euros, peut-être 2300 euros.")]
    monkeypatch.setattr(audio_agent, "transcribe", fake(segments))
    r = run_agent(AudioAgent, WAV, media_type="audio").result
    assert not any(e.evidence_id.endswith("-amount") for e in r.evidences)
    assert any(e.evidence_id.endswith("-incident-date") for e in r.evidences)
    assert any(e.code == "needs_human_review" and "montants" in e.message for e in r.errors)
    assert r.status == "partial"


def test_without_timestamps_facts_point_to_the_whole_recording(monkeypatch):
    monkeypatch.setattr(audio_agent, "transcribe", fake(DECLARATION, timestamps=False))
    r = run_agent(AudioAgent, WAV, media_type="audio").result
    assert "sans horodatage" in ev(r, "-transcript").claim
    d = ev(r, "-incident-date")
    assert d.source_ref.endswith("#t=0.00,21.00") and "start_ms" not in d.attributes


def test_no_inference_on_the_person(monkeypatch):
    """Emotion, stress, tone, hesitation or credibility are never produced."""
    monkeypatch.setattr(audio_agent, "transcribe", fake(DECLARATION))
    r = run_agent(AudioAgent, WAV, media_type="audio").result
    for e in r.evidences:
        keys = " ".join(e.attributes).lower()
        assert not any(w in keys for w in FORBIDDEN), keys
        assert not any(w in e.claim.lower() for w in FORBIDDEN), e.claim


@pytest.mark.parametrize("text,expected", [
    ("réparations à 1850 euros", [1850.0]),
    ("environ 1 850 euros", [1850.0]),
    ("soit 2 500,50 €", [2500.5]),
    ("le 3 du mois", []),
])
def test_amount_parsing(text, expected):
    assert audio_agent._amounts(text) == expected


@pytest.mark.parametrize("text,expected", [
    ("le 1er décembre 2026", [date(2026, 12, 1)]),
    ("le 17/11/2026", [date(2026, 11, 17)]),
    ("le 31 février 2026", []),  # not a date: not guessed
])
def test_date_parsing(text, expected):
    assert audio_agent._dates(text) == expected


def test_non_audio_attachment_is_skipped():
    r = run_agent(AudioAgent, SAMPLE / "damage-left-side.svg", media_type="image").result
    assert r.status == "skipped" and not r.errors


def test_attributes_follow_the_core_audio_contract(monkeypatch):
    attributes = pytest.importorskip("backend.evidence.attributes")
    monkeypatch.setattr(audio_agent, "transcribe", fake(DECLARATION))
    r = run_agent(AudioAgent, WAV, media_type="audio").result
    for e in r.evidences:
        contract = {k: v for k, v in e.attributes.items() if k not in ("source_id", "source_sha256")}
        attributes.AudioAttributes.model_validate(contract)
