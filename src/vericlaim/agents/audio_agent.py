"""Audio statement specialist: transcribe a voice statement and extract facts.

Whisper runs locally on CPU (faster-whisper, ``base`` model by default). The transcript
becomes evidence; dates, amounts and damage zones mentioned in the statement are
extracted with the same tolerant parsers used elsewhere and can contradict the form
(the consistency auditor flags mismatches).
"""

from __future__ import annotations

import datetime as dt
import re
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeout
from pathlib import Path
from typing import Callable

from pydantic import BaseModel, ConfigDict, Field

from vericlaim.agents.common import fold_text, json_number, unique_evidence_id
from vericlaim.agents.documents import parse_amount
from vericlaim.agents.zones import zones_in_text
from vericlaim.contracts.claim import Attachment, AttachmentKind
from vericlaim.contracts.evidence import Evidence, SourceType
from vericlaim.contracts.errors import ErrorState, ValidationIssue

_MONTHS = {
    "janvier": 1,
    "fevrier": 2,
    "mars": 3,
    "avril": 4,
    "mai": 5,
    "juin": 6,
    "juillet": 7,
    "aout": 8,
    "septembre": 9,
    "octobre": 10,
    "novembre": 11,
    "decembre": 12,
}

_DATE_ISO = re.compile(r"\b(20\d{2})[-/ ](\d{1,2})[-/ ](\d{1,2})\b")
_DATE_TEXT = re.compile(
    r"\b(\d{1,2})\s+"
    r"(janvier|fevrier|mars|avril|mai|juin|juillet|aout|septembre|octobre|"
    r"novembre|decembre)\s+(\d{4})\b"
)
_AMOUNT = re.compile(r"(\d[\d\s.,]*)\s*(?:euros?|eur|€)")

_MODEL = None

Transcriber = Callable[[Path], str]


class AudioBackendUnavailable(RuntimeError):
    """faster-whisper is not installed."""


class AudioTimeout(RuntimeError):
    """Transcription exceeded its budget."""


class AudioTranscriptionError(RuntimeError):
    """The backend failed to transcribe the file."""


def _load_model(model_name: str):
    global _MODEL
    if _MODEL is None:
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise AudioBackendUnavailable(
                "faster-whisper is not installed; install the [audio] extra"
            ) from exc
        _MODEL = WhisperModel(model_name, device="cpu", compute_type="int8")
    return _MODEL


def transcribe(
    path: Path,
    model_name: str = "base",
    timeout_s: float = 180.0,
) -> str:
    """Transcribe one audio file in French with a hard result deadline."""
    executor = ThreadPoolExecutor(max_workers=1)
    future = executor.submit(_transcribe_sync, path, model_name)
    try:
        return future.result(timeout=timeout_s)
    except FuturesTimeout as exc:
        raise AudioTimeout(f"transcription exceeded {timeout_s:.0f}s") from exc
    finally:
        executor.shutdown(wait=False)


def _transcribe_sync(path: Path, model_name: str) -> str:
    model = _load_model(model_name)
    try:
        segments, _info = model.transcribe(
            str(path),
            language="fr",
            vad_filter=True,
        )
        return " ".join(segment.text.strip() for segment in segments).strip()
    except Exception as exc:
        raise AudioTranscriptionError(str(exc)) from exc


def extract_fields(text: str) -> dict[str, object]:
    """Extract date, amount and zones mentioned in a transcript."""
    folded = fold_text(text)
    fields: dict[str, object] = {}

    match = _DATE_ISO.search(folded)
    if match:
        year, month, day = (int(value) for value in match.groups())
        try:
            fields["date"] = dt.date(year, month, day)
        except ValueError:
            pass
    else:
        match = _DATE_TEXT.search(folded)
        if match:
            day, month_name, year = match.groups()
            try:
                fields["date"] = dt.date(
                    int(year), _MONTHS[month_name], int(day)
                )
            except (ValueError, KeyError):
                pass

    amount_match = _AMOUNT.search(folded)
    if amount_match:
        amount = parse_amount(amount_match.group(1))
        if amount is not None:
            fields["amount_eur"] = amount

    zones = zones_in_text(folded)
    if zones:
        fields["zones"] = sorted(zones)
    return fields


class AudioResult(BaseModel):
    """The outcome of processing one audio attachment."""

    model_config = ConfigDict(extra="forbid")

    attachment: str
    transcript: str = ""
    fields: dict[str, object] = Field(default_factory=dict)
    evidence: list[Evidence] = Field(default_factory=list)
    issues: list[ValidationIssue] = Field(default_factory=list)


def _issue(code: str, state: ErrorState, message: str, reference: str) -> ValidationIssue:
    return ValidationIssue(
        state=state, code=code, message=message, attachment=reference
    )


def process_audio(
    attachment: Attachment,
    taken: set[str],
    transcriber: Transcriber | None = None,
    model_name: str = "base",
    timeout_s: float = 180.0,
) -> AudioResult:
    """Transcribe an audio statement and turn it into evidence."""
    reference = attachment.relative_path
    if attachment.kind is not AttachmentKind.AUDIO:
        return AudioResult(
            attachment=reference,
            issues=[
                _issue(
                    "audio_type_unsupported",
                    ErrorState.EXTRACTION_FAILED,
                    f"{reference} is not an audio attachment",
                    reference,
                )
            ],
        )

    try:
        if transcriber is not None:
            text = transcriber(attachment.path)
        else:
            text = transcribe(attachment.path, model_name, timeout_s)
    except AudioBackendUnavailable as exc:
        return AudioResult(
            attachment=reference,
            issues=[
                _issue(
                    "audio_backend_unavailable",
                    ErrorState.EXTRACTION_FAILED,
                    f"{reference}: {exc}",
                    reference,
                )
            ],
        )
    except AudioTimeout as exc:
        return AudioResult(
            attachment=reference,
            issues=[
                _issue(
                    "audio_timeout",
                    ErrorState.LOW_QUALITY,
                    f"{reference}: {exc}",
                    reference,
                )
            ],
        )
    except AudioTranscriptionError as exc:
        return AudioResult(
            attachment=reference,
            issues=[
                _issue(
                    "audio_transcription_failed",
                    ErrorState.LOW_QUALITY,
                    f"{reference}: {exc}",
                    reference,
                )
            ],
        )

    if not text:
        return AudioResult(
            attachment=reference,
            issues=[
                _issue(
                    "audio_transcription_empty",
                    ErrorState.LOW_QUALITY,
                    f"{reference}: the transcription is empty",
                    reference,
                )
            ],
        )

    fields = extract_fields(text)
    evidence: list[Evidence] = []

    def add(
        base: str,
        claim: str,
        attributes: dict[str, object],
        confidence: float,
        suffix: str = "transcript",
    ) -> None:
        evidence_id = unique_evidence_id(base, taken)
        taken.add(evidence_id)
        evidence.append(
            Evidence(
                evidence_id=evidence_id,
                source_type=SourceType.AUDIO,
                source_ref=f"{reference}#{suffix}",
                claim=claim,
                confidence=confidence,
                attributes=attributes,
            )
        )

    add(
        "ev-audio-transcript",
        f"Transcription de la declaration audio : {text}",
        {"transcript": text},
        0.85,
    )
    date = fields.get("date")
    if isinstance(date, dt.date):
        add(
            "ev-audio-incident-date",
            f"La declaration audio mentionne la date du {date.isoformat()}.",
            {"date": date.isoformat()},
            0.75,
            "date",
        )
    amount = fields.get("amount_eur")
    if amount is not None:
        add(
            "ev-audio-amount",
            f"La declaration audio mentionne un montant de {amount} EUR.",
            {"amount_eur": json_number(amount)},
            0.75,
            "amount",
        )
    zones = fields.get("zones")
    if isinstance(zones, list) and zones:
        add(
            "ev-audio-zone",
            "La declaration audio mentionne la zone : "
            + ", ".join(str(zone) for zone in zones)
            + ".",
            {"zones": zones},
            0.7,
            "zone",
        )
    return AudioResult(
        attachment=reference,
        transcript=text,
        fields=fields,
        evidence=evidence,
    )
