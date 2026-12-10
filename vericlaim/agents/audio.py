"""Audio agent: the policyholder's voice statement, transcribed on this machine, as evidences.

For each audio attachment (optional; most claims have none, and then the agent is skipped):
- ev-audio-<file>-transcript: the automatic transcription with its segments and timestamps
  (the locators), the language, the duration and a quality label;
- ev-audio-<file>-date / -amount / -type / -severity: what the statement says, each read with the
  chat assistant's rule-based parsers and the shared lexicon, each pointing at its segment
  (`source_ref` "<file>#t=start-end").

Speech recognition can mishear. A value is only written when its segment is confident enough
(Whisper average log-probability >= MIN_SEGMENT_LOGPROB and no-speech probability below
MAX_NO_SPEECH). A statement that is too unclear gets `audio_quality: "low"` and no values, and a
statement that could not be transcribed (voice off, file too long) gets `audio_quality:
"unavailable"`. The consistency auditor compares these values with the form; the comparison
only ever asks for a human check (never a fraud review), see vericlaim/facts.py.
"""

import math
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

from vericlaim.agents.base import Agent, AgentOutcome, slugify
from vericlaim.chat import parse, voice
from vericlaim.lexicon import SEVERITY_TERMS, find_terms
from vericlaim.models import Attachment, ClaimInput, Evidence

MIN_SEGMENT_LOGPROB = -1.0  # Whisper's own threshold for a usable segment
MAX_NO_SPEECH = 0.6
MIN_QUALITY_LOGPROB = -1.0  # mean over the statement

Transcriber = Callable[[Path, str | None], dict[str, Any]]


def segment_confidence(avg_logprob: float) -> float:
    """exp(average log-probability), in [0, 1]: Whisper's per-token probability, geometric mean."""
    return round(min(1.0, max(0.0, math.exp(avg_logprob))), 3)


def _usable(seg: dict[str, Any]) -> bool:
    return seg.get("avg_logprob", -9) >= MIN_SEGMENT_LOGPROB and seg.get("no_speech_prob", 0) < MAX_NO_SPEECH


class AudioAgent(Agent):
    """Transcribes voice statements and reads date, amount, incident type and severity words from them."""

    name = "audio"

    def __init__(self, transcriber: Transcriber | None = None, reference_date: date | None = None) -> None:
        self.transcriber = transcriber
        self.reference_date = reference_date

    def _run(self, claim: ClaimInput) -> AgentOutcome:
        audios = [a for a in claim.attachments if a.kind == "audio" and a.exists]
        if not audios:
            return AgentOutcome(status="skipped", detail="no voice statement")
        evs: list[Evidence] = []
        timings: dict[str, float] = {}
        for att in audios:
            slug = slugify(att.path.stem)
            if not att.readable:
                evs.append(self._quality(att, slug, "low", f"the file cannot be read ({att.issue})"))
                continue
            if self.transcriber is None and not voice.available():
                evs.append(
                    self._quality(att, slug, "unavailable", "speech-to-text is not installed or is off")
                )
                continue
            try:
                result = (self.transcriber or voice.transcribe)(att.path, None)
            except (voice.AudioRejected, voice.VoiceUnavailable) as exc:
                evs.append(self._quality(att, slug, "unavailable", str(exc)))
                continue
            timings[att.path.name] = result.get("transcribe_s", 0.0)
            evs.extend(self._evidences(claim, att, slug, result))
        detail = f"{len(audios)} voice statement(s), {len(evs)} evidences"
        return AgentOutcome(
            evidences=evs, detail=detail, metrics={"transcribe_s": timings, "method": voice.method()}
        )

    # evidences -----------------------------------------------------------------------------------
    @staticmethod
    def _quality(att: Attachment, slug: str, quality: str, reason: str) -> Evidence:
        return Evidence(
            evidence_id=f"ev-audio-{slug}-transcript",
            source_type="audio",
            source_ref=att.path.name,
            claim=f"Voice statement {att.path.name}: not used ({reason}).",
            confidence=0.0,
            attributes={"audio_quality": quality, "reason": reason, "audio_transcript": None},
        )

    def _evidences(self, claim: ClaimInput, att: Attachment, slug: str, r: dict[str, Any]) -> list[Evidence]:
        name = att.path.name
        segments: list[dict[str, Any]] = r.get("segments") or []
        text = (r.get("text") or "").strip()
        logprobs = [s["avg_logprob"] for s in segments]
        mean = sum(logprobs) / len(logprobs) if logprobs else -9.0
        low = not text or mean < MIN_QUALITY_LOGPROB or all(not _usable(s) for s in segments)
        quality = "low" if low else "ok"
        duration = float(r.get("duration_s") or 0.0)
        transcript = Evidence(
            evidence_id=f"ev-audio-{slug}-transcript",
            source_type="audio",
            source_ref=f"{name}#t=0-{duration:.1f}",
            claim=(
                f"Voice statement {name} (automatic transcription, {r.get('language') or '?'}, "
                f"{duration:.0f} s): "
                f'"{text}"'
                if text
                else f"Voice statement {name}: no speech could be transcribed."
            ),
            confidence=segment_confidence(mean) if text else 0.0,
            attributes={
                "audio_transcript": text,
                "language": r.get("language"),
                "duration_s": duration,
                "segments": segments,
                "mean_avg_logprob": round(mean, 3),
                "audio_quality": quality,
                "method": r.get("method") or voice.method(),
            },
        )
        if low:
            return [transcript]
        return [transcript, *self._values(claim, name, slug, segments, text)]

    def _values(
        self, claim: ClaimInput, name: str, slug: str, segments: list[dict[str, Any]], text: str
    ) -> list[Evidence]:
        usable = [s for s in segments if _usable(s)]
        out: list[Evidence] = []

        def ev(kind: str, seg: dict[str, Any], claim_text: str, attrs: dict[str, Any]) -> Evidence:
            return Evidence(
                evidence_id=f"ev-audio-{slug}-{kind}",
                source_type="audio",
                source_ref=f"{name}#t={seg['start']:.1f}-{seg['end']:.1f}",
                claim=claim_text,
                confidence=segment_confidence(seg["avg_logprob"]),
                attributes={**attrs, "segment_text": seg["text"], "avg_logprob": seg["avg_logprob"]},
            )

        # Date: "hier" can only be resolved when the declaration date is known (format A).
        reference = claim.declared_at.date() if claim.declared_at else (self.reference_date or date.today())
        relative = claim.declared_at is not None
        dated = [(s, parse.written_dates(s["text"], reference, relative)) for s in usable]
        found = sorted({d for _, ds in dated for d in ds})
        if len(found) == 1:
            seg = next(s for s, ds in dated if ds)
            out.append(
                ev(
                    "date",
                    seg,
                    f"The voice statement gives the incident date {found[0].isoformat()}.",
                    {"audio_date": found[0].isoformat()},
                )
            )
        # Amount: one amount next to a currency word, numbers spelled out included.
        amounts = [(s, parse.parse_amount(s["text"], require_currency=True)) for s in usable]
        values = {a.value for _, a in amounts if a.ok}
        if len(values) == 1:
            seg = next(s for s, a in amounts if a.ok)
            amount = values.pop()
            out.append(
                ev(
                    "amount",
                    seg,
                    f"The voice statement mentions an amount of {amount:g} EUR.",
                    {"audio_amount_eur": amount},
                )
            )
        # Incident type: exactly one type named in the whole statement.
        kinds = parse.incident_type_candidates(" ".join(s["text"] for s in usable))
        if len(kinds) == 1:
            seg = next((s for s in usable if parse.incident_type_candidates(s["text"])), usable[0])
            out.append(
                ev(
                    "type",
                    seg,
                    f"The voice statement describes the incident as '{kinds[0]}'.",
                    {"audio_incident_type": kinds[0]},
                )
            )
        # Severity words, with the same lexicon as the written description.
        for seg in usable:
            tags, words = find_terms(seg["text"], SEVERITY_TERMS)
            if tags:
                hint = "major" if "major" in tags else "minor"
                out.append(
                    ev(
                        "severity",
                        seg,
                        f"The voice statement uses severity words ({', '.join(words)}).",
                        {"audio_severity_hint": hint, "audio_severity_words": words},
                    )
                )
                break
        return out
