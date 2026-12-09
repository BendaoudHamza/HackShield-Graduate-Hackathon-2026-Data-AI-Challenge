"""Audio statement specialist supporting ASR via FreeLLMAPI, WAV validation, and transcripts."""

from __future__ import annotations

import asyncio
import io
import re
import time
import wave

from pydantic import BaseModel, Field

from vericlaim.llm.client import LiteLLMClient, LLMUnavailableError
from vericlaim.schemas.claim_input import AttachmentRef, ClaimBundle, ErrorState
from vericlaim.schemas.decision import StageTelemetry
from vericlaim.schemas.evidence_store import EvidenceItem, SourceType
from vericlaim.specialists.base import (
    SpecialistResult,
    make_evidence_id,
    normalize_date_to_iso,
    normalize_eur_amount,
    sanitize_untrusted_text,
)

AUDIO_EXTENSIONS = {".wav", ".mp3", ".m4a", ".ogg", ".flac", ".webm"}


class AudioStatementExtraction(BaseModel):
    """Structured extraction schema from a claimant's spoken statement."""

    claimed_incident_date: str | None = None
    claimed_zone: str | None = None
    claimed_amount_eur: float | None = Field(default=None, ge=0.0)
    contradiction_or_stress_cues: list[str] = Field(default_factory=list)
    summary: str
    confidence: float = Field(default=0.85, ge=0.0, le=1.0)


def _inspect_wav_metadata(raw_bytes: bytes) -> tuple[bool, float, str | None]:
    """Validate WAV header readability and return (ok, duration_seconds, error)."""
    try:
        with wave.open(io.BytesIO(raw_bytes), "rb") as wf:
            frames = wf.getnframes()
            rate = wf.getframerate()
            duration = frames / float(rate) if rate > 0 else 0.0
            if duration < 0.05:
                return False, duration, "Fichier audio WAV trop court (< 50ms)."
            return True, round(duration, 2), None
    except (wave.Error, EOFError, OSError) as exc:
        return False, 0.0, f"En-tete WAV invalide ou corrompu ({exc})."


def _parse_audio_transcript_regex(text: str) -> AudioStatementExtraction:
    """Deterministic fallback extracting date, zone, amount, and hesitation cues from transcript."""
    date_match = re.search(r"(\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[/.\-]\d{1,2}[/.\-]\d{4})", text)
    amount_match = re.search(
        r"([0-9]+(?:[ \u00a0\u202f.,][0-9]+)*)\s*(?:EUR|euros?|€)", text, re.IGNORECASE
    )
    low = text.lower()

    zone: str | None = None
    if "portiere" in low or "left door" in low or "lateral" in low:
        zone = "portiere avant gauche"
    elif "pare-chocs" in low or "bumper" in low:
        zone = "pare-chocs avant"
    elif "arriere" in low or "rear" in low:
        zone = "arriere"

    cues: list[str] = []
    for kw in ("je ne sais plus", "peut-etre", "pas sur", "hesit", "uncertain", "forgot"):
        if kw in low:
            cues.append(f"Hesitation detectee dans la declaration audio ('{kw}').")

    amount_val = normalize_eur_amount(amount_match.group(1)) if amount_match else None
    claimed_date = normalize_date_to_iso(date_match.group(1)) if date_match else None
    summary = text.strip().replace("\n", " ")[:220]
    return AudioStatementExtraction(
        claimed_incident_date=claimed_date,
        claimed_zone=zone,
        claimed_amount_eur=amount_val,
        contradiction_or_stress_cues=cues,
        summary=f"Declaration audio : {summary}",
        confidence=0.86,
    )


class AudioStatementSpecialist:
    """Processes audio recordings (via FreeLLMAPI ASR) or text transcripts into EvidenceStore."""

    def __init__(self, llm_client: LiteLLMClient | None = None) -> None:
        self.llm_client = llm_client or LiteLLMClient()

    def _is_audio_attachment(self, att: AttachmentRef) -> bool:
        return att.declared_type == "audio" or att.path.suffix.lower() in AUDIO_EXTENSIONS

    async def _process_audio(
        self,
        att: AttachmentRef,
    ) -> tuple[list[EvidenceItem], ErrorState | None, str | None, StageTelemetry]:
        start = time.perf_counter()
        filename = att.path.name
        ev_id = make_evidence_id("ev-audio", att.path.stem)

        if not att.path.exists():
            msg = f"Piece audio introuvable : {att.label or filename}."
            return (
                [],
                ErrorState.EXTRACTION_FAILED,
                msg,
                StageTelemetry(
                    stage=f"audio:{filename}",
                    status="error",
                    latency_ms=(time.perf_counter() - start) * 1000.0,
                    error_state=ErrorState.EXTRACTION_FAILED,
                    detail=msg,
                ),
            )

        raw_bytes = await asyncio.to_thread(att.path.read_bytes)
        if not raw_bytes:
            msg = f"Fichier audio vide : {filename}."
            return (
                [],
                ErrorState.LOW_QUALITY,
                msg,
                StageTelemetry(
                    stage=f"audio:{filename}",
                    status="error",
                    latency_ms=(time.perf_counter() - start) * 1000.0,
                    error_state=ErrorState.LOW_QUALITY,
                    detail=msg,
                ),
            )

        suffix = att.path.suffix.lower()
        transcript = ""
        duration_sec: float | None = None
        transcription_method = "transcript_text"

        if suffix in AUDIO_EXTENSIONS:
            if len(raw_bytes) < 44:
                msg = f"Fichier audio corrompu ou tronque ({filename})."
                return (
                    [],
                    ErrorState.LOW_QUALITY,
                    msg,
                    StageTelemetry(
                        stage=f"audio:{filename}",
                        status="error",
                        latency_ms=(time.perf_counter() - start) * 1000.0,
                        error_state=ErrorState.LOW_QUALITY,
                        detail=msg,
                    ),
                )

            if suffix == ".wav":
                wav_ok, duration_sec, wav_err = _inspect_wav_metadata(raw_bytes)
                if not wav_ok:
                    msg = wav_err or f"Audio WAV invalide ({filename})."
                    return (
                        [],
                        ErrorState.LOW_QUALITY,
                        msg,
                        StageTelemetry(
                            stage=f"audio:{filename}",
                            status="error",
                            latency_ms=(time.perf_counter() - start) * 1000.0,
                            error_state=ErrorState.LOW_QUALITY,
                            detail=msg,
                        ),
                    )

            try:
                transcript = await self.llm_client.transcribe_audio(raw_bytes, filename=filename)
                transcription_method = "freellmapi_asr"
            except LLMUnavailableError:
                companion = att.path.with_suffix(".txt")
                if companion.exists():
                    transcript = await asyncio.to_thread(companion.read_text, encoding="utf-8")
                    transcription_method = "companion_transcript"
                else:
                    msg = (
                        "Transcription audio indisponible sans passerelle "
                        f"ASR/FreeLLMAPI ({filename})."
                    )
                    return (
                        [],
                        ErrorState.EXTRACTION_FAILED,
                        msg,
                        StageTelemetry(
                            stage=f"audio:{filename}",
                            status="error",
                            latency_ms=(time.perf_counter() - start) * 1000.0,
                            error_state=ErrorState.EXTRACTION_FAILED,
                            detail=msg,
                        ),
                    )
        else:
            transcript = raw_bytes.decode("utf-8", errors="replace").strip()

        if not transcript.strip():
            msg = f"Transcription audio vide : {filename}."
            return (
                [],
                ErrorState.LOW_QUALITY,
                msg,
                StageTelemetry(
                    stage=f"audio:{filename}",
                    status="error",
                    latency_ms=(time.perf_counter() - start) * 1000.0,
                    error_state=ErrorState.LOW_QUALITY,
                    detail=msg,
                ),
            )

        sanitized, injection_hits = sanitize_untrusted_text(transcript)
        extracted: AudioStatementExtraction | None = None
        used_llm = transcription_method == "freellmapi_asr"
        routed_via: str | None = None
        prompt_tokens = 0
        completion_tokens = 0
        cost_usd = 0.0

        if self.llm_client.is_enabled and sanitized.strip():
            try:
                extracted, stats = await self.llm_client.complete_structured(
                    system_prompt=(
                        "Tu es un analyste de declaration audio d'assurance auto. "
                        "Extrais les faits objectifs de la transcription sans inventer."
                    ),
                    user_prompt=f"Transcription ({filename}) :\n\n{sanitized[:3000]}",
                    response_model=AudioStatementExtraction,
                )
                used_llm = True
                routed_via = stats.routed_via or stats.model
                prompt_tokens = stats.prompt_tokens
                completion_tokens = stats.completion_tokens
                cost_usd = stats.cost_usd
            except LLMUnavailableError:
                extracted = None

        if extracted is None:
            extracted = _parse_audio_transcript_regex(sanitized)

        evidences = [
            EvidenceItem(
                evidence_id=ev_id,
                source_type=SourceType.AUDIO,
                source_ref=f"{filename}#transcript",
                claim=extracted.summary,
                confidence=extracted.confidence,
                attributes={
                    "transcript": sanitized[:500],
                    "claimed_incident_date": extracted.claimed_incident_date,
                    "claimed_zone": extracted.claimed_zone,
                    "claimed_amount_eur": extracted.claimed_amount_eur,
                    "stress_or_hesitation_cues": extracted.contradiction_or_stress_cues,
                    "duration_seconds": duration_sec,
                    "transcription_method": transcription_method,
                    "prompt_injection_detected": bool(injection_hits),
                },
            )
        ]

        return (
            evidences,
            None,
            "Prompt injection detectee dans transcription audio." if injection_hits else None,
            StageTelemetry(
                stage=f"audio:{filename}",
                status="ok",
                latency_ms=(time.perf_counter() - start) * 1000.0,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                cost_usd=cost_usd,
                used_llm=used_llm,
                routed_via=routed_via,
            ),
        )

    async def extract(self, bundle: ClaimBundle) -> SpecialistResult:
        """Process all audio attachments concurrently."""
        audio_atts = [att for att in bundle.attachments if self._is_audio_attachment(att)]
        if not audio_atts:
            return SpecialistResult(stage_name="audio_specialist")

        async with asyncio.TaskGroup() as tg:
            tasks = [tg.create_task(self._process_audio(att)) for att in audio_atts]

        result = SpecialistResult(stage_name="audio_specialist")
        for task in tasks:
            items, err_state, note, telemetry = task.result()
            result.telemetry.append(telemetry)
            result.evidences.extend(items)
            if err_state is not None:
                result.error_states.append(err_state)
            if note is not None:
                result.notes.append(note)
        return result
