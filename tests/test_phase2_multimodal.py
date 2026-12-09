"""Phase 2 tests: AudioStatementSpecialist, EXIF metadata, PDF extraction, and 4-modality flow."""

from __future__ import annotations

import io
import struct
import wave
from pathlib import Path

import pytest
from PIL import Image, ImageDraw
from reportlab.pdfgen import canvas

from vericlaim.config import Settings, get_settings
from vericlaim.llm import LiteLLMClient, LLMCallStats
from vericlaim.orchestrator import VeriClaimOrchestrator
from vericlaim.schemas import (
    AttachmentRef,
    ClaimBundle,
    ErrorState,
    IncidentInfo,
    PolicyInfo,
    SourceType,
    validate_against_contract_schema,
)
from vericlaim.specialists import (
    AudioStatementSpecialist,
    DocumentSpecialist,
    ImageDamageSpecialist,
)


def _offline_settings(tmp_path: Path) -> Settings:
    return get_settings().model_copy(
        update={
            "offline_mode": True,
            "sqlite_path": tmp_path / "p2.sqlite3",
            "telemetry_path": tmp_path / "p2.jsonl",
        }
    )


def _make_wav_bytes(duration_sec: float = 0.2, rate: int = 8000) -> bytes:
    buf = io.BytesIO()
    n_frames = int(duration_sec * rate)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(struct.pack("<" + "h" * n_frames, *([0] * n_frames)))
    return buf.getvalue()


@pytest.mark.asyncio
async def test_audio_transcript_isolated_from_document_specialist(tmp_path: Path) -> None:
    transcript = tmp_path / "call_statement.txt"
    transcript.write_text(
        "Le 2026-11-17 j'ai touche la portiere avant gauche, devis estime a 1850 EUR.",
        encoding="utf-8",
    )
    bundle = ClaimBundle(
        claim_id="CLM-AUD-01",
        estimated_amount_eur=1850,
        incident=IncidentInfo(date="2026-11-17", incident_type="collision"),
        policy=PolicyInfo(policy_id="POL-A", coverage=["collision_damage"]),
        attachments=[
            AttachmentRef(declared_type="audio", path=transcript, label="call_statement.txt")
        ],
    )
    client = LiteLLMClient(_offline_settings(tmp_path))

    doc_res = await DocumentSpecialist(client).extract(bundle)
    assert doc_res.evidences == []

    aud_res = await AudioStatementSpecialist(client).extract(bundle)
    assert not aud_res.error_states
    assert len(aud_res.evidences) == 1
    ev = aud_res.evidences[0]
    assert ev.source_type == SourceType.AUDIO
    assert ev.attributes["claimed_incident_date"] == "2026-11-17"
    assert ev.attributes["claimed_zone"] == "portiere avant gauche"
    assert ev.attributes["claimed_amount_eur"] == 1850.0


@pytest.mark.asyncio
async def test_audio_wav_asr_via_freellmapi_and_error_fallbacks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wav_path = tmp_path / "declaration.wav"
    wav_path.write_bytes(_make_wav_bytes())

    corrupt_wav = tmp_path / "corrupt.wav"
    corrupt_wav.write_bytes(b"RIFF____BAD_WAV_HEADER_WITH_ENOUGH_BYTES_TO_PASS_LEN_CHECK_123456")

    cfg = Settings(
        LLM_API_BASE="http://127.0.0.1:3001/v1",
        LLM_MODEL="auto",
        VERICLAIM_OFFLINE_MODE=False,
    )
    client = LiteLLMClient(cfg)

    async def fake_transcribe(audio_bytes: bytes, *, filename: str) -> str:
        return "Accident le 2026-11-17 sur la portiere avant gauche pour 1850 EUR."

    from vericlaim.specialists.audio_specialist import AudioStatementExtraction

    async def fake_structured(**kwargs: object) -> tuple[AudioStatementExtraction, LLMCallStats]:
        return (
            AudioStatementExtraction(
                claimed_incident_date="2026-11-17",
                claimed_zone="portiere avant gauche",
                claimed_amount_eur=1850.0,
                summary="Declaration client confirme un choc lateral gauche de 1850 EUR.",
                confidence=0.93,
            ),
            LLMCallStats(
                latency_ms=12.0,
                prompt_tokens=20,
                completion_tokens=15,
                routed_via="groq/whisper",
                used_llm=True,
            ),
        )

    monkeypatch.setattr(client, "transcribe_audio", fake_transcribe)
    monkeypatch.setattr(client, "complete_structured", fake_structured)

    bundle = ClaimBundle(
        claim_id="CLM-AUD-WAV",
        estimated_amount_eur=1850,
        incident=IncidentInfo(date="2026-11-17", incident_type="collision"),
        policy=PolicyInfo(policy_id="POL-A", coverage=["collision_damage"]),
        attachments=[
            AttachmentRef(declared_type="audio", path=wav_path, label="declaration.wav"),
            AttachmentRef(declared_type="audio", path=corrupt_wav, label="corrupt.wav"),
        ],
    )
    res = await AudioStatementSpecialist(client).extract(bundle)
    assert ErrorState.LOW_QUALITY in res.error_states
    assert len(res.evidences) == 1
    assert res.evidences[0].evidence_id == "ev-audio-declaration"
    assert res.telemetry[0].routed_via == "groq/whisper"


@pytest.mark.asyncio
async def test_image_specialist_extracts_exif_date_from_jpeg(tmp_path: Path) -> None:
    jpg_path = tmp_path / "damage_exif.jpg"
    img = Image.new("RGB", (240, 160), color=(220, 220, 220))
    draw = ImageDraw.Draw(img)
    draw.rectangle([30, 30, 180, 120], outline=(190, 20, 20), width=6)
    exif = img.getexif()
    exif[306] = "2026:11:17 14:25:00"
    img.save(jpg_path, format="JPEG", exif=exif.tobytes())

    bundle = ClaimBundle(
        claim_id="CLM-EXIF",
        estimated_amount_eur=1000,
        incident=IncidentInfo(date="2026-11-17", incident_type="collision"),
        policy=PolicyInfo(policy_id="POL-E", coverage=["collision_damage"]),
        attachments=[AttachmentRef(declared_type="image", path=jpg_path, label="damage_exif.jpg")],
    )
    res = await ImageDamageSpecialist(LiteLLMClient(_offline_settings(tmp_path))).extract(bundle)
    assert not res.error_states
    assert len(res.evidences) == 1
    assert res.evidences[0].attributes["exif_date"] == "2026-11-17"


@pytest.mark.asyncio
async def test_real_pdf_and_4_modality_end_to_end(tmp_path: Path) -> None:
    pdf_path = tmp_path / "devis_reel.pdf"
    c = canvas.Canvas(str(pdf_path))
    c.drawString(72, 750, "DEVIS DE REPARATION AUTOMOBILE")
    c.drawString(72, 730, "Reference: DEV-PDF-901")
    c.drawString(72, 710, "Zone: portiere avant gauche")
    c.drawString(72, 690, "Total TTC: 1850 EUR")
    c.drawString(72, 670, "Date du devis: 2026-11-18")
    c.save()

    audio_txt = tmp_path / "memo_audio.txt"
    audio_txt.write_text(
        "Bonjour, sinistre le 2026-11-17 sur la portiere avant gauche, devis 1850 EUR.",
        encoding="utf-8",
    )

    settings = _offline_settings(tmp_path)
    svg_left = (settings.sample_claim_path.parent / "damage-left-side.svg").resolve()
    raw_claim = {
        "claim_id": "CLM-4MOD-001",
        "domain": "auto",
        "estimated_amount_eur": 1850,
        "incident": {
            "date": "2026-11-17",
            "type": "collision",
            "description": "Choc lateral gauche.",
        },
        "policy": {
            "policy_id": "POL-4MOD",
            "effective_from": "2026-01-01",
            "effective_to": "2026-12-31",
            "coverage": ["collision_damage"],
            "deductible_eur": 300,
        },
        "attachments": [
            {"type": "image", "path": str(svg_left)},
            {"type": "pdf", "path": pdf_path.name},
            {"type": "audio", "path": audio_txt.name},
        ],
    }

    orchestrator = VeriClaimOrchestrator(settings=settings, persist=False)
    res = await orchestrator.process_raw_payload(raw_claim, base_dir=tmp_path)

    assert res.evidence_store is not None
    validate_against_contract_schema(res.evidence_store, settings.schema_path)
    source_types = {e.source_type for e in res.evidence_store.evidences}
    assert source_types == {
        SourceType.FORM,
        SourceType.CONTRACT,
        SourceType.IMAGE,
        SourceType.PDF,
        SourceType.AUDIO,
    }
    assert res.decision.eligible_amount_eur == 1550.0
