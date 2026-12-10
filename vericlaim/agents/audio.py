"""Audio agent: the policyholder's voice statement, transcribed on this machine, as evidences.

For each audio attachment (optional; most claims have none, and then the agent is skipped):
- ev-audio-<file>-transcript: the automatic transcription with its segments and timestamps
  (the locators), the language, the duration and a quality label;
- ev-audio-<file>-date / -amount / -type / -severity: what the statement says, each read with the
  chat assistant's rule-based parsers and the shared lexicon, each pointing at its segment
  (`source_ref` "<file>#t=start-end").

Speech recognition can mishear. A value is only written when its segment is confident enough
(Whisper average log-probability >= MIN_SEGMENT_LOGPROB and no-speech probability below
MAX_NO_SPEECH). A spoken amount or date is only compared when every word that carries its value
(digits and number words such as "mille", "deux", "cents"; the day, the month and relative words
such as "hier" or "avant-hier") has a word probability of at least MIN_WORD_PROBABILITY. The
currency word ("euros", "EUR", "€") and filler words ("de", "et", "le") only locate the value and
are not gated. Otherwise the agent writes ev-audio-<file>-amount-unclear / -date-unclear instead
of the value: no comparison, a note asking the handler to listen. A statement that is too unclear
gets `audio_quality: "low"` and no values, and a statement that could not be transcribed (voice
off, file too long) gets `audio_quality: "unavailable"`. The consistency auditor compares these
values with the form; the comparison only ever asks for a human check (never a fraud review), see
vericlaim/facts.py.
"""

import math
import re
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

from vericlaim.agents.base import Agent, AgentOutcome, slugify
from vericlaim.agents.document import MONTHS
from vericlaim.chat import parse, voice
from vericlaim.lexicon import SEVERITY_TERMS, find_terms
from vericlaim.models import Attachment, ClaimInput, Evidence

MIN_SEGMENT_LOGPROB = -1.0  # Whisper's own threshold for a usable segment
MAX_NO_SPEECH = 0.6
MIN_QUALITY_LOGPROB = -1.0  # mean over the statement
MIN_WORD_PROBABILITY = 0.6  # every value word of a spoken amount or date, else it is "unclear"
CURRENCY_WORDS = frozenset({"euro", "euros", "eur", "dollar", "dollars", "usd"})  # locate, never gated
CONNECTORS = frozenset({"et", "and"})  # inside a number ("vingt et un"), not gated
RELATIVE_WORDS = frozenset({"hier", "yesterday", "today", "aujourd", "aujourdhui", "demain", "tomorrow"})

Transcriber = Callable[[Path, str | None], dict[str, Any]]


def segment_confidence(avg_logprob: float) -> float:
    """exp(average log-probability), in [0, 1]: Whisper's per-token probability, geometric mean."""
    return round(min(1.0, max(0.0, math.exp(avg_logprob))), 3)


def _usable(seg: dict[str, Any]) -> bool:
    return seg.get("avg_logprob", -9) >= MIN_SEGMENT_LOGPROB and seg.get("no_speech_prob", 0) < MAX_NO_SPEECH


def _tokens(word: str) -> list[str]:
    """A transcribed word as normalised sub-tokens ("aujourd'hui," -> ["aujourd", "hui"])."""
    return re.sub(r"[^a-z0-9€]+", " ", parse._norm(word.replace("€", " € ").replace("  ", " "))).split()


def _has_digit(word: str) -> bool:
    return any(c.isdigit() for c in word)


def _is_currency(word: str) -> bool:
    return "€" in word or "$" in word or any(t in CURRENCY_WORDS for t in _tokens(word))


def _is_number(word: str) -> bool:
    """Part of a spoken number: digits, number words, or a connector inside the number."""
    toks = [t for t in _tokens(word) if t != "€"]
    return bool(toks) and all(_has_digit(t) or t in parse.NUMBER_WORDS or t in CONNECTORS for t in toks)


def _is_value_word(word: str) -> bool:
    """A word that carries the amount's value (gated): digits or a number word, not a connector."""
    return _has_digit(word) or any(t in parse.NUMBER_WORDS for t in _tokens(word))


def amount_words(words: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The words that carry a spoken amount's value: the digits and number words right before a
    currency word (or right after it, as in "EUR 1200"), or a currency word written with its digits
    ("€1,200"). The currency word itself and connectors are not returned. Empty when the segment has
    no word timings."""
    picked: set[int] = set()
    for i, w in enumerate(words):
        if not _is_currency(w["word"]):
            continue
        if _has_digit(w["word"]):  # "€1,200." or "1200€": the value is in this word
            picked.add(i)
        run: list[int] = []
        j = i - 1
        while j >= 0 and _is_number(words[j]["word"]):
            run.append(j)
            j -= 1
        if not run and not _has_digit(w["word"]):  # nothing before: "EUR 1200"
            j = i + 1
            while j < len(words) and _is_number(words[j]["word"]):
                run.append(j)
                j += 1
        picked.update(k for k in run if _is_value_word(words[k]["word"]))
    return [words[i] for i in sorted(picked)]


def date_words(words: list[dict[str, Any]], relative: bool) -> list[dict[str, Any]]:
    """The words that carry a date: month names with the day or year numbers next to them, numeric
    dates (14/10), and relative words such as "hier" or "avant-hier" when relative dates are read.
    Filler words ("le", "soir", "of") are not returned."""
    picked: set[int] = set()
    for i, w in enumerate(words):
        toks = _tokens(w["word"])
        if relative and "avant" in toks and i + 1 < len(words) and "hier" in _tokens(words[i + 1]["word"]):
            picked.add(i)  # "avant" + "hier" written as two words
        if any(t in MONTHS for t in toks):
            picked.add(i)
            for j in (i - 2, i - 1, i + 1, i + 2):
                if 0 <= j < len(words) and any(c.isdigit() for c in words[j]["word"]):
                    picked.add(j)
        elif re.search(r"\d{1,4}[/.-]\d{1,2}", w["word"]) or (relative and RELATIVE_WORDS & set(toks)):
            picked.add(i)
    return [words[i] for i in sorted(picked)]


def lowest(words: list[dict[str, Any]]) -> float | None:
    """Lowest word probability, or None when there are no word timings (the gate then passes)."""
    probs = [float(w["probability"]) for w in words if w.get("probability") is not None]
    return round(min(probs), 3) if probs else None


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
            words = date_words(seg.get("words") or [], relative)
            low = lowest(words)
            if low is not None and low < MIN_WORD_PROBABILITY:
                out.append(
                    ev(
                        "date-unclear",
                        seg,
                        f"The date in the voice statement is unclear (heard {found[0].isoformat()}, lowest "
                        f"word confidence {low:.2f}); it is not compared with the form.",
                        {
                            "audio_date_unclear": True,
                            "audio_date_heard": found[0].isoformat(),
                            "min_word_probability": low,
                            "unclear_words": [w["word"] for w in words],
                        },
                    )
                )
            else:
                out.append(
                    ev(
                        "date",
                        seg,
                        f"The voice statement gives the incident date {found[0].isoformat()}.",
                        {"audio_date": found[0].isoformat(), "min_word_probability": low},
                    )
                )
        # Amount: one amount next to a currency word, numbers spelled out included.
        amounts = [(s, parse.parse_amount(s["text"], require_currency=True)) for s in usable]
        values = {a.value for _, a in amounts if a.ok}
        if len(values) == 1:
            seg = next(s for s, a in amounts if a.ok)
            amount = values.pop()
            words = amount_words(seg.get("words") or [])
            low = lowest(words)
            if low is not None and low < MIN_WORD_PROBABILITY:
                out.append(
                    ev(
                        "amount-unclear",
                        seg,
                        f"The amount in the voice statement is unclear (heard {amount:g} EUR, lowest word "
                        f"confidence {low:.2f}); it is not compared with the form.",
                        {
                            "audio_amount_unclear": True,
                            "audio_amount_heard_eur": amount,
                            "min_word_probability": low,
                            "unclear_words": [w["word"] for w in words],
                        },
                    )
                )
            else:
                out.append(
                    ev(
                        "amount",
                        seg,
                        f"The voice statement mentions an amount of {amount:g} EUR.",
                        {"audio_amount_eur": amount, "min_word_probability": low},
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
