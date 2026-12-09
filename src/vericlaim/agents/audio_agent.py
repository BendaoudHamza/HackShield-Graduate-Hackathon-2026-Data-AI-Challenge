"""Optional Cloud Audio Claim Statement Agent via Groq `whisper-large-v3-turbo`."""

from __future__ import annotations

from pathlib import Path

from vericlaim.agents.intake_agent import infer_zone_from_text
from vericlaim.llm.groq_client import GroqClient, GroqCloudError
from vericlaim.models.schemas import AttachmentSpec, CallTelemetry, ErrorCode, EvidenceItem
from vericlaim.models.validator import slugify_id


def analyze_audio(
    attachments: list[AttachmentSpec], client: GroqClient
) -> tuple[list[EvidenceItem], list[ErrorCode], list[CallTelemetry]]:
    evidences: list[EvidenceItem] = []
    errors: list[ErrorCode] = []
    calls: list[CallTelemetry] = []

    for att in attachments:
        if att.type != "audio":
            continue
        path = Path(att.resolved_path) if att.resolved_path else Path(att.path)
        if not path.exists():
            continue
        try:
            transcript, tel = client.transcribe_audio(path)
            calls.append(tel)
            if not transcript:
                errors.append(ErrorCode.LOW_QUALITY)
                continue
            evidences.append(
                EvidenceItem(
                    evidence_id=slugify_id(f"audio-{path.stem[:24]}"),
                    source_type="audio",
                    source_ref=path.name,
                    claim=f"Transcribed claimant audio statement: '{transcript[:240]}'",
                    confidence=0.88,
                    attributes={
                        "file_name": path.name,
                        "transcript": transcript,
                        "zone": infer_zone_from_text(transcript),
                    },
                )
            )
        except GroqCloudError:
            errors.append(ErrorCode.EXTRACTION_FAILED)

    return evidences, errors, calls
