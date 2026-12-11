"""Tests for the audio statement specialist."""

import datetime as dt
from decimal import Decimal

import pytest

from vericlaim.agents.audio_agent import (
    AudioBackendUnavailable,
    extract_fields,
    process_audio,
)
from vericlaim.contracts.claim import Attachment, AttachmentKind


def _audio(path) -> Attachment:
    return Attachment(
        path=path,
        relative_path=path.name,
        kind=AttachmentKind.AUDIO,
        exists=path.is_file(),
        size_bytes=path.stat().st_size if path.is_file() else None,
    )


def test_extract_fields_from_transcript():
    text = (
        "Bonjour, je declare un sinistre le 17 novembre 2026. "
        "Un choc lateral sur la portiere avant gauche. "
        "Le montant est de 1850 euros."
    )

    fields = extract_fields(text)

    assert fields["date"] == dt.date(2026, 11, 17)
    assert fields["amount_eur"] == Decimal("1850")
    assert "front_left_door" in fields["zones"]


def test_process_audio_with_stub_transcriber(tmp_path):
    path = tmp_path / "statement.mp3"
    path.write_bytes(b"fake audio")
    text = "Sinistre le 2026-11-17, montant 1850 euros, portiere avant gauche."

    result = process_audio(_audio(path), set(), transcriber=lambda _: text)

    assert result.issues == []
    assert "sinistre" in result.transcript.lower()
    ids = {entry.evidence_id for entry in result.evidence}
    assert ids == {
        "ev-audio-transcript",
        "ev-audio-incident-date",
        "ev-audio-amount",
        "ev-audio-zone",
    }


def test_process_audio_backend_unavailable(tmp_path):
    path = tmp_path / "statement.mp3"
    path.write_bytes(b"fake audio")

    def unavailable(_):
        raise AudioBackendUnavailable("not installed")

    result = process_audio(_audio(path), set(), transcriber=unavailable)

    assert [issue.code for issue in result.issues] == ["audio_backend_unavailable"]


def test_real_transcription_of_synthetic_statement(repo_root):
    pytest.importorskip("faster_whisper")
    fixture = repo_root / "tests" / "fixtures" / "voice-statement.mp3"

    result = process_audio(_audio(fixture), set(), model_name="base")

    assert result.issues == []
    assert "sinistre" in result.transcript.lower()
    assert result.fields["date"] == dt.date(2026, 11, 17)
    assert result.fields["amount_eur"] == Decimal("1850")
    assert "front_left_door" in result.fields["zones"]
