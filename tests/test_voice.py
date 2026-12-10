"""Voice: transcriber limits, the audio agent, voice/form cross-checks and the voice endpoints.

The transcriber is the fake from conftest.py (scripted text, instant) except in the one test marked
`real_whisper`, which runs faster-whisper on clip 1 when the package and the model are present.
Voice differences must only ever ask for a human check: never fraud review, never a fraud weight.
"""

import json
import re
import shutil
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from api import views
from api.main import create_app
from tests.conftest import DEMO_AUDIO
from vericlaim import fraud, writer
from vericlaim.agents import AudioAgent, DocumentAgent, FormAgent, ImageAgent, PolicyAgent
from vericlaim.agents import audio as audio_agent
from vericlaim.chat import parse, voice
from vericlaim.config import REPO_ROOT, SYNTHETIC_CLAIMS
from vericlaim.consistency import SEVERITY_BY_CODE
from vericlaim.evidence import validate_store
from vericlaim.intake import load_claim
from vericlaim.models import EVIDENCE_ID_PATTERN
from vericlaim.orchestrator import run_claim

AUDIO_CLAIMS = DEMO_AUDIO / "claims.json"
PHOTO = REPO_ROOT / "data" / "vehide" / "validation" / "validation" / "02012020_082354image536102.jpg"
CLIP1 = DEMO_AUDIO / "clip1-fr-consistent-synthetic.wav"
AUDIO_CODES = {
    "audio_date_mismatch",
    "audio_amount_mismatch",
    "audio_type_mismatch",
    "audio_severity_mismatch",
    "audio_low_quality",
    "audio_not_transcribed",
    "audio_amount_unclear",
    "audio_date_unclear",
}
needs_photo = pytest.mark.skipif(not PHOTO.is_file(), reason="VehiDE images not on this machine")


def said(
    text: str, avg_logprob: float = -0.2, no_speech: float = 0.01, word_probs: dict[str, float] | None = None
):
    """A transcriber that hears `text` in one segment with the given confidence.

    With `word_probs`, the segment carries word timings like faster-whisper's: each word gets the
    probability given for it (punctuation stripped), 0.95 otherwise.
    """
    words = (
        [
            {"word": w, "start": 0.0, "end": 0.0, "probability": word_probs.get(w.strip(".,"), 0.95)}
            for w in text.split()
        ]
        if word_probs is not None
        else None
    )

    def transcribe(audio_path: Any, lang: Any = None, use_cache: bool = True) -> dict[str, Any]:
        segment: dict[str, Any] = {
            "start": 0.0,
            "end": 6.0,
            "text": text,
            "avg_logprob": avg_logprob,
            "no_speech_prob": no_speech,
        }
        if words is not None:
            segment["words"] = words
        return {
            "text": text,
            "language": "fr",
            "duration_s": 6.0,
            "segments": [segment],
            "transcribe_s": 0.0,
            "method": "fake",
        }

    return transcribe


def codes(result: Any) -> set[str]:
    return {i.split("]", 1)[1].split("(", 1)[0].strip() for i in result.store.consistency.issues if "]" in i}


def run(claim_id: str, transcriber: Any = None) -> Any:
    agents = None
    if transcriber is not None:
        agents = [FormAgent(), DocumentAgent(), ImageAgent(), AudioAgent(transcriber), PolicyAgent()]
    return run_claim(AUDIO_CLAIMS, claim_id=claim_id, out_root=None, agents=agents)


# --- parsers ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "amount"),
    [
        ("le devis est de mille deux cents euros", 1200),
        ("trois mille euros", 3000),
        ("one thousand two hundred euros", 1200),
        ("quatre-vingt-dix euros", 90),
        ("the quote is €1200", 1200),
    ],
)
def test_amounts_said_in_words(text: str, amount: int) -> None:
    got = parse.parse_amount(text, require_currency=True)
    assert got.ok and got.value == amount


def test_words_to_digits_leaves_ordinary_words() -> None:
    assert parse.words_to_digits("un panneau est enfoncé") == "un panneau est enfoncé"


# --- transcriber limits ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "data", "ok"),
    [
        ("a.wav", b"RIFF\x00\x00\x00\x00WAVEfmt ", True),
        ("a.webm", b"\x1a\x45\xdf\xa3rest", True),
        ("a.ogg", b"OggSrest", True),
        ("a.m4a", b"\x00\x00\x00\x18ftypM4A ", True),
        ("a.wav", b"not a wave file", False),
        ("a.mp3", b"ID3", False),
        ("a.wav", b"", False),
        ("a.wav", b"RIFF" + b"\x00" * 4 + b"WAVE" + b"\x00" * voice.MAX_BYTES, False),
    ],
)
def test_audio_type_checks(name: str, data: bytes, ok: bool) -> None:
    assert (voice.audio_type_error(name, data) is None) is ok


def test_voice_can_be_switched_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.undo()  # drop the conftest fake: test the real availability check
    monkeypatch.setenv(voice.VOICE_ENV, "off")
    assert voice.available() is False


# --- audio agent -----------------------------------------------------------------------------------


def test_agent_skips_claims_without_audio(syn_claim: Any) -> None:
    result = AudioAgent(said("rien")).run(syn_claim("CLM-SYN-001"))
    assert result.status.status == "skipped" and result.evidences == []


def test_audio_evidences_are_schema_valid() -> None:
    res = run("PHO-AUD-002")
    audio = [e for e in res.store.evidences if e.source_type == "audio"]
    ids = {e.evidence_id for e in audio}
    stem = "ev-audio-clip2-fr-amount-synthetic"
    assert {f"{stem}-transcript", f"{stem}-amount"} <= ids
    assert all(re.fullmatch(EVIDENCE_ID_PATTERN, i) for i in ids)
    validate_store(res.store)  # JSON schema of the EvidenceStore
    transcript = next(e for e in audio if e.evidence_id.endswith("-transcript"))
    assert transcript.attributes["segments"][0]["start"] == 0.0
    assert transcript.source_ref.startswith("clip2-fr-amount-synthetic.wav#t=")
    amount = next(e for e in audio if e.evidence_id.endswith("-amount"))
    assert amount.attributes["audio_amount_eur"] == 3000
    assert amount.source_ref == "clip2-fr-amount-synthetic.wav#t=0.0-8.0"


# --- word-confidence gate --------------------------------------------------------------------------

AMOUNT_SAID = "Hier soir une voiture m'a percuté, le devis est de trois mille euros."


def test_amount_and_date_words_are_picked() -> None:
    def w(*pairs: tuple[str, float]) -> list[dict[str, Any]]:
        return [{"word": word, "probability": prob} for word, prob in pairs]

    spoken = w(("devis", 0.9), ("est", 0.9), ("de", 0.9), ("mille", 0.5), ("deux", 0.6), ("cents", 0.55))
    picked = audio_agent.amount_words([*spoken, *w(("euros.", 0.96))])
    assert [x["word"] for x in picked] == ["mille", "deux", "cents"]  # the currency word is not gated
    assert audio_agent.lowest(picked) == 0.5
    assert [x["word"] for x in audio_agent.amount_words(w(("is", 0.9), ("€1,200.", 0.4)))] == ["€1,200."]
    assert [x["word"] for x in audio_agent.amount_words(w(("EUR", 0.9), ("1200", 0.8)))] == ["1200"]
    said_ = w(("de", 0.2), ("vingt", 0.9), ("et", 0.1), ("un", 0.9), ("dollars", 0.1))
    assert [x["word"] for x in audio_agent.amount_words(said_)] == ["vingt", "un"]  # no filler, no unit
    dated = w(("Hier", 0.3), ("soir,", 0.9), ("le", 0.9), ("14", 0.8), ("octobre.", 0.7))
    assert [x["word"] for x in audio_agent.date_words(dated, True)] == ["Hier", "14", "octobre."]
    assert [x["word"] for x in audio_agent.date_words(dated, False)] == ["14", "octobre."]
    split = w(("avant", 0.5), ("hier", 0.9), ("soir", 0.1))
    assert [x["word"] for x in audio_agent.date_words(split, True)] == ["avant", "hier"]
    assert audio_agent.lowest([]) is None  # no word timings: the gate lets the value through


def test_unclear_amount_is_not_compared() -> None:
    """A word of the amount below MIN_WORD_PROBABILITY: no mismatch, an 'unclear' note instead."""
    res = run("PHO-AUD-002", said(AMOUNT_SAID, word_probs={"trois": 0.95, "mille": 0.41, "euros": 0.95}))
    found = codes(res)
    assert "audio_amount_mismatch" not in found and "audio_amount_unclear" in found
    ev = next(e for e in res.store.evidences if e.evidence_id.endswith("-amount-unclear"))
    assert ev.attributes["audio_amount_heard_eur"] == 3000
    assert ev.attributes["min_word_probability"] == 0.41
    assert not any(
        e.evidence_id.startswith("ev-audio") and e.evidence_id.endswith("-amount")
        for e in res.store.evidences
    )
    assert views.audio_note(found) == "The amount is unclear in the recording: listen to it."
    check = views.audio_check(found)
    assert check["status"] == "unknown" and "listen to it" in check["detail"]
    validate_store(res.store)


def test_clear_amount_is_still_compared() -> None:
    """Only the value words are gated: an unsure "euros" (0.43, as medium heard clip 2) does not hide
    a clearly heard "trois mille"."""
    res = run(
        "PHO-AUD-002", said(AMOUNT_SAID, word_probs={"trois": 0.9, "mille": 0.9, "euros": 0.43, "de": 0.2})
    )
    found = codes(res)
    assert "audio_amount_mismatch" in found and "audio_amount_unclear" not in found


def test_unclear_date_is_not_compared() -> None:
    text = "Le 15 octobre une voiture m'a percuté, le devis est de mille deux cents euros."
    res = run("PHO-AUD-001", said(text, word_probs={"octobre": 0.3}))  # the form says 14 October
    found = codes(res)
    assert "audio_date_unclear" in found and "audio_date_mismatch" not in found
    assert views.audio_note(found) == "The date is unclear in the recording: listen to it."


# --- cross-checks: human review only ---------------------------------------------------------------


def test_audio_findings_have_no_fraud_weight() -> None:
    assert not AUDIO_CODES & set(fraud.WEIGHTS)
    assert {SEVERITY_BY_CODE[c] for c in AUDIO_CODES} <= {"minor", "info"}


def test_consistent_voice_statement_changes_nothing() -> None:
    with_voice = run("PHO-AUD-001")
    without = run_claim(
        REPO_ROOT / "data" / "demo-photo-claims" / "claims.json", claim_id="PHO-001", out_root=None
    )
    assert not codes(with_voice) & AUDIO_CODES
    for key in ("decision", "route", "rule_fired", "eligible_amount_eur", "fraud_risk"):
        assert getattr(with_voice.decision, key) == getattr(without.decision, key)


@pytest.mark.parametrize(
    ("claim_id", "transcript", "code"),
    [
        ("PHO-AUD-002", None, "audio_amount_mismatch"),
        (
            "PHO-AUD-001",
            "L'accident a eu lieu le 3 décembre 2026, une voiture m'a percuté.",
            "audio_date_mismatch",
        ),
        ("PHO-AUD-001", "On m'a volé ma voiture devant chez moi.", "audio_type_mismatch"),
        pytest.param("PHO-AUD-003", None, "audio_severity_mismatch", marks=needs_photo),
    ],
)
def test_each_difference_asks_for_a_human_check(claim_id: str, transcript: str | None, code: str) -> None:
    res = run(claim_id, said(transcript) if transcript else None)
    assert code in codes(res)
    assert res.decision.route == "human_review"
    assert res.store.fraud.score == 0.0  # a voice difference never adds to the fraud score
    if PHOTO.is_file():  # without the VehiDE photo, R1 (missing attachment) fires first, also human review
        assert res.decision.rule_fired == "R6_human_review" and res.decision.fraud_risk == "low"
        assert any("c-04" in c.lower() for c in res.decision.citations)


def test_unclear_recording_is_not_compared() -> None:
    res = run("PHO-AUD-002", said("trois mille euros", avg_logprob=-1.6))
    found = codes(res)
    assert "audio_low_quality" in found and "audio_amount_mismatch" not in found
    transcript = next(e for e in res.store.evidences if e.evidence_id.endswith("-transcript"))
    assert transcript.attributes["audio_quality"] == "low"
    assert res.decision.route != "fraud_review"


def test_untranscribable_recording_is_recorded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(voice, "available", lambda: False)
    res = run("PHO-AUD-002")
    assert "audio_not_transcribed" in codes(res)
    assert res.decision.route != "fraud_review"


def test_claims_without_audio_are_unchanged() -> None:
    """Same decisions and evidences with and without the audio agent on every synthetic claim."""
    no_audio = [FormAgent(), DocumentAgent(), ImageAgent(), PolicyAgent()]
    ids = [r["claim_id"] for r in json.loads(SYNTHETIC_CLAIMS.read_text(encoding="utf-8"))]
    for claim_id in ids:
        a = run_claim(SYNTHETIC_CLAIMS, claim_id=claim_id, out_root=None)
        b = run_claim(SYNTHETIC_CLAIMS, claim_id=claim_id, out_root=None, agents=no_audio)
        assert a.decision.model_dump(exclude={"duration_ms"}) == b.decision.model_dump(
            exclude={"duration_ms"}
        )
        assert [e.evidence_id for e in a.store.evidences] == [e.evidence_id for e in b.store.evidences]
        assert a.store.fraud.score == b.store.fraud.score


# --- API -------------------------------------------------------------------------------------------


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.delenv(writer.LLM_ENV, raising=False)
    return TestClient(create_app(runtime_dir=tmp_path / "runtime", web_dist=None))


def test_capabilities(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    import api.main

    settings = voice.settings()
    monkeypatch.setattr(api.main, "ollama_reachable", lambda: False)  # no network call in tests
    assert client.get("/api/capabilities").json() == {
        "voice": True,
        "llm": False,
        "ollama": False,
        "voice_model": settings["model"],
        "voice_device": settings["device"],
    }
    assert settings["device"] in {"cpu", "cuda"}
    monkeypatch.setattr(voice, "available", lambda: False)
    assert client.get("/api/capabilities").json()["voice"] is False


def test_voice_controls_are_hidden_without_voice() -> None:
    """The web app renders every microphone control only when /api/capabilities says voice=true."""
    web = REPO_ROOT / "web" / "src"
    home = (web / "pages" / "ClientHome.tsx").read_text(encoding="utf-8")
    chat = (web / "pages" / "ChatAssistant.tsx").read_text(encoding="utf-8")

    def guarded(source: str, tag: str, guard: str) -> bool:
        spots = [m.start() for m in re.finditer(re.escape(tag), source)]
        return bool(spots) and all(guard in source[max(0, i - 120) : i] for i in spots)

    assert guarded(home, "<VoiceStatementRecorder", "caps.voice &&")
    assert guarded(chat, "<MicButton", "voice && (")
    assert "voice={caps.voice}" in home
    assert "if (audio && caps.voice) body.append('audio'" in home


def _chat(client: TestClient) -> str:
    return client.post("/api/chat/start", json={"lang": "fr"}).json()["session_id"]


def test_dictation_returns_text_and_sends_nothing(client: TestClient) -> None:
    sid = _chat(client)
    before = client.post("/api/chat/start", json={"lang": "fr", "session_id": sid}).json()["transcript"]
    files = {"file": (CLIP1.name, CLIP1.read_bytes(), "audio/wav")}
    res = client.post("/api/chat/voice", data={"session_id": sid, "lang": "fr"}, files=files)
    assert res.status_code == 200, res.text
    assert "mille deux cents euros" in res.json()["text"]
    after = client.post("/api/chat/start", json={"lang": "fr", "session_id": sid}).json()["transcript"]
    assert [m for m in after if m["role"] == "client"] == [m for m in before if m["role"] == "client"]


def test_dictated_message_is_marked_and_parsed_like_typed(client: TestClient) -> None:
    typed, dictated = _chat(client), _chat(client)
    a = client.post("/api/chat/message", json={"session_id": typed, "text": "POL-SYN-AUTO-001", "lang": "fr"})
    b = client.post(
        "/api/chat/message",
        json={"session_id": dictated, "text": "POL-SYN-AUTO-001", "lang": "fr", "dictated": True},
    )
    assert a.json()["draft"] == b.json()["draft"]
    last_a = [m for m in a.json()["transcript"] if m["role"] == "client"][-1]
    last_b = [m for m in b.json()["transcript"] if m["role"] == "client"][-1]
    assert "dictated" not in last_a and last_b["dictated"] is True


@pytest.mark.parametrize(
    ("name", "data", "status"),
    [("x.wav", b"not audio", 415), ("x.mp3", b"ID3xxxx", 415)],
)
def test_dictation_rejects_bad_files(client: TestClient, name: str, data: bytes, status: int) -> None:
    sid = _chat(client)
    res = client.post("/api/chat/voice", data={"session_id": sid}, files={"file": (name, data, "audio/wav")})
    assert res.status_code == status


def test_dictation_unavailable(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(voice, "available", lambda: False)
    sid = _chat(client)
    files = {"file": (CLIP1.name, CLIP1.read_bytes(), "audio/wav")}
    assert client.post("/api/chat/voice", data={"session_id": sid}, files=files).status_code == 503


def _submit(client: TestClient, audio: tuple[str, bytes] | None, incident_date: str | None = None) -> Any:
    quote = (DEMO_AUDIO / "attachments" / "PHO-AUD-estimate.txt").read_bytes()
    files: list[tuple[str, tuple[str, bytes, str]]] = [("estimate", ("quote.txt", quote, "text/plain"))]
    if audio:
        files.append(("audio", (audio[0], audio[1], "audio/wav")))
    data = {
        "policy_id": "POL-PHO-001",
        "incident_date": incident_date or (date.today() - timedelta(days=1)).isoformat(),  # clips say "hier"
        "incident_type": "collision",
        "description": "Hit by another car at a traffic light; one panel is dented.",
        "declared_amount": "1200",
    }
    return client.post("/api/submit", data=data, files=files)


def test_submit_with_voice_statement(client: TestClient, tmp_path: Path) -> None:
    clip2 = DEMO_AUDIO / "clip2-fr-amount-synthetic.wav"
    res = _submit(client, (clip2.name, clip2.read_bytes()))
    assert res.status_code == 200, res.text
    ref = res.json()["claim_ref"]
    folder = tmp_path / "runtime" / "claims" / ref / "attachments"
    assert (folder / "voice-statement.wav").read_bytes() == clip2.read_bytes()
    view = client.get(f"/api/claims/{ref}/handler-view").json()
    [statement] = view["voice"]
    assert statement["file"] == "voice-statement.wav" and statement["segments"]
    assert statement["note"] == (
        "The voice statement seems to differ from the form on: amount. Automatic transcription can be "
        "wrong: listen to the recording."
    )
    check = next(c for c in view["checks"] if c["label"] == "Voice statement consistent with the form")
    assert check["status"] == "warning"
    assert view["decision"]["route"] == "human_review"
    audio = client.get(f"/api/attachments/{ref}/voice-statement.wav")
    assert audio.status_code == 200 and audio.headers["content-type"] == "audio/wav"
    assert audio.content == clip2.read_bytes()


def test_submit_without_voice_statement_has_no_voice_block(client: TestClient) -> None:
    res = _submit(client, None)
    view = client.get(f"/api/claims/{res.json()['claim_ref']}/handler-view").json()
    assert view["voice"] == []
    assert all(c["label"] != "Voice statement consistent with the form" for c in view["checks"])


@pytest.mark.parametrize(("days_ago", "date_flagged"), [(1, False), (3, True)])
def test_web_claim_reads_hier_against_the_submission_date(
    client: TestClient, tmp_path: Path, days_ago: int, date_flagged: bool
) -> None:
    """A web claim records when it was declared, so "hier" in the voice statement is compared with the
    form's incident date (clip 1 says "Hier soir")."""
    incident = date.today() - timedelta(days=days_ago)
    res = _submit(client, (CLIP1.name, CLIP1.read_bytes()), incident_date=incident.isoformat())
    assert res.status_code == 200, res.text
    ref = res.json()["claim_ref"]
    [record] = json.loads((tmp_path / "runtime" / "claims" / ref / "claims.json").read_text(encoding="utf-8"))
    assert datetime.fromisoformat(record["declared_at"]).date() == date.today()
    store = client.get(f"/api/claims/{ref}/handler-view").json()
    [statement] = store["voice"]
    assert ("date" in (statement["note"] or "")) is date_flagged
    result = load_claim(tmp_path / "runtime" / "claims" / ref / "claims.json", claim_id=ref)
    assert result.claim is not None and result.claim.declared_at is not None


def test_submit_rejects_a_fake_recording(client: TestClient) -> None:
    assert _submit(client, ("voice.wav", b"this is not audio")).status_code == 415


def test_demo_catalog_lists_the_voice_claims(client: TestClient) -> None:
    voice_claims = [c for c in client.get("/api/claims").json() if c["group"] == "Voice"]
    assert [c["claim_ref"] for c in voice_claims] == ["PHO-AUD-001", "PHO-AUD-002", "PHO-AUD-003"]


# --- real model --------------------------------------------------------------------------------------


def _model_cached() -> bool:
    try:
        from huggingface_hub import try_to_load_from_cache
    except ImportError:
        return False
    found = try_to_load_from_cache(f"Systran/faster-whisper-{voice.DEFAULT_MODEL}", "model.bin")
    return isinstance(found, str)


@pytest.mark.real_whisper
@pytest.mark.skipif(
    not voice.available() or not _model_cached(), reason="faster-whisper or its model missing"
)
def test_real_transcription_of_clip_1(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")  # never download during tests
    monkeypatch.delenv(voice.MODEL_ENV, raising=False)
    shutil.copy2(CLIP1, tmp_path / CLIP1.name)
    out = voice.transcribe(tmp_path / CLIP1.name, "fr")
    assert out["language"] == "fr" and 6 < out["duration_s"] < 12
    text = out["text"].lower()
    for word in ("voiture", "feu rouge", "panneau", "devis"):
        assert word in text
    assert out["segments"] and all(s["end"] > s["start"] for s in out["segments"])
    loaded = load_claim(AUDIO_CLAIMS, claim_id="PHO-AUD-001")
    assert loaded.claim is not None and any(a.kind == "audio" for a in loaded.claim.attachments)
