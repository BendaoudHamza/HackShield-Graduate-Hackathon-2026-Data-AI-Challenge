"""The audio agent: the voice statement read as WAV, transcribed (by a fake model here: the real Qwen3-ASR run is
marked `model`), stored as one record, and read by the side reader with the written description.
"""

from __future__ import annotations

import io
import wave

import numpy as np
import pytest

from conftest import needs_postgres, photo
from vericlaim.agents.audio_agent import (
    CONFIDENCE,
    SAMPLE_RATE,
    AudioError,
    Transcript,
    read_wav,
    transcribe_wav,
    transcript_record,
)


def wav(seconds: float = 1.0, rate: int = SAMPLE_RATE, channels: int = 1, width: int = 2) -> bytes:
    """A 440 Hz tone at half volume as a WAV file."""
    t = np.arange(int(seconds * rate)) / rate
    tone = 0.5 * np.sin(2 * np.pi * 440 * t)
    frames = np.repeat(tone[:, None], channels, axis=1).reshape(-1)
    if width == 1:
        raw = (frames * 127 + 128).astype(np.uint8).tobytes()
    elif width == 2:
        raw = (frames * 32767).astype("<i2").tobytes()
    elif width == 3:
        ints = (frames * 8388607).astype("<i4")
        raw = b"".join(int(v).to_bytes(4, "little", signed=True)[:3] for v in ints)
    else:
        raw = (frames * 2147483647).astype("<i4").tobytes()
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(width)
        w.setframerate(rate)
        w.writeframes(raw)
    return out.getvalue()


class FakeTranscriber:
    name = "fake-asr"

    def __init__(self, text: str = "On m'a percuté à l'arrière droit au feu rouge.", language: str | None = "French",
                 error: Exception | None = None):
        self.text, self.language, self.error = text, language, error
        self.heard: list[np.ndarray] = []

    def transcribe(self, samples):
        self.heard.append(samples)
        if self.error:
            raise self.error
        return self.text, self.language

    def unload(self) -> None:
        pass


@pytest.mark.parametrize("width", [1, 2, 3, 4])
def test_every_pcm_width_is_read_as_the_same_tone(width):
    samples, seconds = read_wav(wav(width=width), max_seconds=180)
    assert seconds == 1.0 and len(samples) == SAMPLE_RATE and samples.dtype == np.float32
    assert 0.45 < np.abs(samples).max() <= 0.51


def test_stereo_at_48_khz_becomes_16_khz_mono():
    samples, seconds = read_wav(wav(seconds=2, rate=48_000, channels=2), max_seconds=180)
    assert seconds == 2.0 and len(samples) == 2 * SAMPLE_RATE
    assert 0.45 < np.abs(samples).max() <= 0.51


def test_a_file_that_is_not_wav_or_too_long_is_refused():
    with pytest.raises(AudioError, match="not a WAV file"):
        read_wav(b"\x1a\x45\xdf\xa3" + b"\x00" * 64, max_seconds=180)  # WebM
    with pytest.raises(AudioError, match="at most 2 s"):
        read_wav(wav(seconds=3), max_seconds=2)


def test_the_record_quotes_what_was_heard():
    t = transcribe_wav(wav(seconds=4), FakeTranscriber(), max_seconds=180)
    record = transcript_record("data/uploads/X/voice_statement.wav", t, "fake-asr")
    assert record.evidence_id == "ev-audio-transcript" and record.source_type == "audio"
    assert record.confidence == CONFIDENCE
    assert record.claim == "The voice statement (4 s, French) says: \"On m'a percuté à l'arrière droit au feu rouge.\""
    assert record.attributes == {"text": "On m'a percuté à l'arrière droit au feu rouge.", "language": "French",
                                 "seconds": 4.0, "model": "fake-asr", "expected_language": True}


def test_an_unexpected_language_or_silence_asks_for_a_person():
    other = transcript_record("v.wav", Transcript("Hola, choqué el coche", "Spanish", 3.0), "m")
    assert other.confidence < CONFIDENCE and "a person should listen to it" in other.claim
    silent = transcript_record("v.wav", Transcript("", None, 3.0), "m")
    assert silent.confidence < CONFIDENCE and "no speech" in silent.claim


FORM = {"policy_id": "POL-SYN-AUTO-001", "contact_email": "claimant@example.com", "incident_date": "2026-11-17",
        "incident_type": "collision", "incident_location": "Parking public, zone A", "estimated_amount_eur": "900"}


VOICE_ONLY = "Statement given by voice recording (see attachment)."  # what the portal sends with no written text


def send(client, voice: bytes, name: str = "statement.wav", description: str = VOICE_ONLY) -> str:
    answer = client.post("/claims", data={**FORM, "description": description}, files={
        "damage_closeup": ("a.jpg", photo(), "image/jpeg"), "whole_car": ("b.jpg", photo(), "image/jpeg"),
        "voice_statement": (name, voice, "audio/wav" if name.endswith(".wav") else "audio/webm")})
    assert answer.status_code == 201, answer.text
    return answer.json()["claim_id"]


@needs_postgres
def test_the_pipeline_transcribes_and_the_side_reader_reads_the_transcript(client):
    from test_side_reader import FakeSideModel

    from conftest import fake_models
    from vericlaim.config import get_settings
    from vericlaim.db import new_session
    from vericlaim.evidence_store import load_evidences
    from vericlaim.orchestrator import run_claim

    claim_id = send(client, wav(seconds=2))
    transcriber, sides = FakeTranscriber(), FakeSideModel({"front_rear": "rear", "left_right": "right"})
    with new_session() as session:
        run_claim(session, claim_id, fake_models(documents=None, audio=transcriber, sides=sides), get_settings())
        records = {e.evidence_id: e for e in load_evidences(session, claim_id)}
    assert len(transcriber.heard) == 1 and len(transcriber.heard[0]) == 2 * SAMPLE_RATE
    assert records["ev-audio-transcript"].attributes["text"] == "On m'a percuté à l'arrière droit au feu rouge."
    assert sides.texts == [f"{VOICE_ONLY} On m'a percuté à l'arrière droit au feu rouge."]  # the text, then the voice
    assert records["ev-form-description-side"].attributes["front_rear"] == "rear"

    runs = client.get(f"/claims/{claim_id}/evidences").json()["runs"]
    run = next(r for r in runs if r["agent"] == "audio_agent")
    assert (run["status"], run["model"]) == ("ok", "fake-asr")


@needs_postgres
def test_a_statement_the_agent_cannot_read_goes_to_a_person(client):
    """A WebM sent by an old browser is not read: an error record, and the arbiter's rule 4 sends it to a person."""
    from conftest import fake_models
    from vericlaim.config import get_settings
    from vericlaim.db import new_session
    from vericlaim.evidence_store import load_evidences
    from vericlaim.orchestrator import run_claim

    claim_id = send(client, b"\x1a\x45\xdf\xa3" + b"\x00" * 64, name="statement.webm",
                    description="Choc latéral gauche lors d'une manœuvre de stationnement.")
    with new_session() as session:
        record = run_claim(session, claim_id, fake_models(documents=None, audio=FakeTranscriber()), get_settings())
        failed = {e.evidence_id: e for e in load_evidences(session, claim_id)}["ev-audio-agent-failed"]
    assert failed.attributes["error_state"] == "extraction_failed" and "not a WAV file" in failed.claim
    assert record.route == "human_review"


@needs_postgres
def test_a_claim_without_a_voice_statement_gets_no_record(client):
    from conftest import fake_models
    from vericlaim.config import get_settings
    from vericlaim.db import new_session
    from vericlaim.evidence_store import load_evidences
    from vericlaim.orchestrator import run_claim

    answer = client.post("/claims", data={**FORM, "description": "Choc latéral gauche lors d'une manœuvre."}, files={
        "damage_closeup": ("a.jpg", photo(), "image/jpeg"), "whole_car": ("b.jpg", photo(), "image/jpeg")})
    claim_id = answer.json()["claim_id"]
    transcriber = FakeTranscriber()
    with new_session() as session:
        run_claim(session, claim_id, fake_models(documents=None, audio=transcriber), get_settings())
        assert not any(e.source_type == "audio" for e in load_evidences(session, claim_id))
    assert transcriber.heard == []


@pytest.mark.model
def test_qwen3_asr_transcribes_a_spoken_sample():
    """The real model (downloads Qwen/Qwen3-ASR-0.6B-hf, about 1.5 GB). A tone has no words: an empty or short
    answer, and no crash on the graphics card or the CPU.
    """
    from vericlaim.agents.audio_agent import QwenTranscriber
    from vericlaim.config import get_settings

    model = QwenTranscriber(get_settings())
    try:
        text, _ = model.transcribe(read_wav(wav(seconds=2), max_seconds=180)[0])
        assert isinstance(text, str) and len(text) < 200
    finally:
        model.unload()


def test_the_speech_model_makes_room_on_the_graphics_card_or_uses_the_processor(monkeypatch):
    """Ollama holds 4 of the 6 GB: its models are unloaded first; with still no room, the processor is used."""
    import vericlaim.agents.audio_agent as audio
    from vericlaim.config import get_settings

    free = iter([1_000_000_000, 1_000_000_000, 5_000_000_000])
    calls: list[str] = []
    monkeypatch.setattr(audio, "gpu_free_bytes", lambda: next(free))
    monkeypatch.setattr(audio, "free_ollama", lambda url: calls.append(url) or ["numind/nuextract3:q4_k_m"])
    monkeypatch.setattr(audio.time, "sleep", lambda s: None)
    model = audio.QwenTranscriber(get_settings())
    assert model._pick_device() == "cuda" and len(calls) == 1

    monkeypatch.setattr(audio, "gpu_free_bytes", lambda: 1_000_000_000)
    assert model._pick_device() == "cpu"
    monkeypatch.setattr(audio, "gpu_free_bytes", lambda: 0)  # no graphics card: Ollama is left alone
    calls.clear()
    assert model._pick_device() == "cpu" and calls == []


@needs_postgres
def test_the_admin_can_transcribe_the_voice_again(client, monkeypatch):
    """The button "Transcribe the voice again": the audio agent runs on its own, the speech model is freed after
    it, and the claim is decided again.
    """
    import vericlaim.admin_api as admin_api

    claim_id = send(client, wav(seconds=2))
    transcriber = FakeTranscriber(text="Rayure sur la portière gauche.")
    freed: list[bool] = []
    transcriber.unload = lambda: freed.append(True)
    monkeypatch.setattr(admin_api, "speech_model", lambda: transcriber)
    assert client.post(f"/admin/claims/{claim_id}/rerun", params={"agent": "audio"}).status_code == 202
    records = client.get(f"/claims/{claim_id}/evidences").json()["evidences"]
    transcript = next(e for e in records if e["evidence_id"] == "ev-audio-transcript")
    assert transcript["attributes"]["text"] == "Rayure sur la portière gauche."
    assert freed == [True]
    assert client.get(f"/admin/claims/{claim_id}/decision").status_code == 200


@needs_postgres
def test_a_voice_statement_is_transcribed_after_submit_even_with_the_other_agents_off(client, monkeypatch):
    """Photo and document reading off at submit: the voice is still transcribed, with no decision yet."""
    import vericlaim.orchestrator as orchestrator
    from vericlaim.config import get_settings

    transcriber = FakeTranscriber()
    monkeypatch.setattr(orchestrator, "speech_model", lambda: transcriber)
    monkeypatch.setattr(get_settings(), "transcribe_voice", True)
    claim_id = send(client, wav(seconds=2))  # the API runs run_after_submit in the background
    records = client.get(f"/claims/{claim_id}/evidences").json()["evidences"]
    assert any(e["evidence_id"] == "ev-audio-transcript" for e in records)
    assert client.get(f"/admin/claims/{claim_id}/decision").status_code == 404


# --------------------------------------------------------------------------- the facts of the statement

STATEMENT = ("Bonjour, le 17 novembre vers 18 heures, au parking du Morocco Mall à Casablanca, une Clio immatriculée "
             "12345-A-6 a reculé dans ma voiture. Le pare-chocs arrière et le feu arrière gauche sont cassés. "
             "Personne n'est blessé, la police n'est pas venue.")
ANSWER = {"incident_date": "2026-11-17", "incident_time": "vers 18 heures",
          "location": "parking du Morocco Mall, Casablanca", "incident_type": "collision",
          "damage_zone": "arrière gauche",
          # the last part is not in the statement: the model made it up
          "damaged_parts": ["pare-chocs arrière", "feu arrière gauche", "rétroviseur droit"],
          "other_vehicle": {"plate": "12345-A-6", "make_model": "Clio", "insurer": None},
          "injuries": "no", "police_called": "no"}


class FakeReader:
    model = "fake-nuextract"

    def __init__(self, answer=None, error: Exception | None = None):
        self.answer, self.error, self.texts = answer or ANSWER, error, []

    def read(self, text):
        self.texts.append(text)
        if self.error:
            raise self.error
        return self.answer


def test_the_statement_facts_become_one_record_each():
    from vericlaim.agents.statement_reader import STATEMENT_CONFIDENCE, statement_records

    records = {e.evidence_id: e for e in statement_records("v.wav", STATEMENT, ANSWER, "fake-nuextract")}
    assert set(records) == {"ev-audio-incident-date", "ev-audio-incident-time", "ev-audio-location",
                            "ev-audio-incident-type", "ev-audio-damage", "ev-audio-other-vehicle",
                            "ev-audio-injuries", "ev-audio-police"}
    assert all(e.source_type == "audio" and e.confidence == STATEMENT_CONFIDENCE for e in records.values())
    date = records["ev-audio-incident-date"].attributes
    assert (date["month_day"], date["incident_date"]) == ("11-17", None)  # no year is said: the model's 2026 is dropped
    assert records["ev-audio-damage"].attributes["parts"] == ["pare-chocs arrière", "feu arrière gauche"]  # said only
    assert records["ev-audio-other-vehicle"].attributes["plate"] == "12345-A-6"
    assert records["ev-audio-injuries"].claim == "Nobody was hurt, says the voice statement."


def test_a_date_without_a_year_is_read_as_the_model_writes_it():
    """NuExtract3 answers '--11-10' when the year is not said (seen on the French voice test case V2)."""
    from vericlaim.agents.statement_reader import statement_records

    text = "Bonjour. Le 10 novembre, sur le boulevard périphérique, une voiture m'a doublé de trop près."
    records = {e.evidence_id: e for e in statement_records("v.wav", text, {"incident_date": "--11-10"}, "m")}
    date = records["ev-audio-incident-date"].attributes
    assert (date["month_day"], date["incident_date"]) == ("11-10", None)


def test_a_fact_the_statement_does_not_say_is_dropped():
    """No day or month spoken: no date (the model would have computed it); an invented plate or place: none."""
    from vericlaim.agents.statement_reader import statement_records

    text = "Hier quelqu'un a rayé ma portière."
    answer = {"incident_date": "2026-12-09", "location": "Rabat", "other_vehicle": {"plate": "999-B-1"},
              "incident_type": "not_said", "injuries": "not_said"}
    assert statement_records("v.wav", text, answer, "m") == []


def test_the_voice_is_compared_with_the_form():
    """Another day, another kind of incident, the other side of the car: three contradictions."""
    from conftest import ev
    from vericlaim.consistency import audit_consistency

    form = [ev("ev-form-incident-date", date="2026-11-17"), ev("ev-form-incident-type", type="collision"),
            ev("ev-pdf-estimate-zone", "pdf", zone="avant droit")]
    same = [ev("ev-audio-incident-date", "audio", month_day="11-17"),
            ev("ev-audio-incident-type", "audio", incident_type="collision"),
            ev("ev-audio-damage", "audio", zone="avant droit", parts=[])]
    assert audit_consistency(form + same).status == "consistent"
    other = [ev("ev-audio-incident-date", "audio", month_day="11-20"),
             ev("ev-audio-incident-type", "audio", incident_type="theft"),
             ev("ev-audio-damage", "audio", zone="arrière gauche", parts=[])]
    result = audit_consistency(form + other)
    assert result.status == "inconsistent"
    assert [i.split(":")[0] for i in result.issues] == ["incident_date_mismatch", "incident_type_mismatch",
                                                        "damage_zone_mismatch"]


@needs_postgres
def test_the_audio_agent_stores_the_transcript_and_its_facts(client):
    from conftest import fake_models
    from vericlaim.config import get_settings
    from vericlaim.db import AgentRunRow, new_session
    from vericlaim.documents import ExtractionError
    from vericlaim.evidence_store import load_evidences
    from vericlaim.orchestrator import run_claim

    claim_id = send(client, wav(seconds=2))
    reader = FakeReader()
    with new_session() as session:
        run_claim(session, claim_id, fake_models(documents=None, audio=FakeTranscriber(text=STATEMENT),
                                                 statement=reader), get_settings())
        audio = {e.evidence_id for e in load_evidences(session, claim_id) if e.source_type == "audio"}
        assert reader.texts == [STATEMENT]
        assert {"ev-audio-transcript", "ev-audio-incident-date", "ev-audio-damage"} <= audio

        # The document model is down: the transcript stays, the run says why the facts are missing.
        down = FakeReader(error=ExtractionError("model server not reachable"))
        run_claim(session, claim_id, fake_models(documents=None, audio=FakeTranscriber(text=STATEMENT),
                                                 statement=down), get_settings())
        audio = {e.evidence_id for e in load_evidences(session, claim_id) if e.source_type == "audio"}
        run = session.query(AgentRunRow).filter_by(claim_id=claim_id, agent="audio_agent") \
            .order_by(AgentRunRow.run_id.desc()).first()
    assert audio == {"ev-audio-transcript"}
    assert run.status == "error" and "model server not reachable" in run.errors[0]
