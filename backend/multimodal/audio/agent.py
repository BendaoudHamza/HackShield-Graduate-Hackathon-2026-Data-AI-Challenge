"""AudioAgent: timestamped transcription of a voice declaration, nothing more.

Produces, per audio attachment:
  * ev-audio-<key>-transcript : the transcript (untrusted text), language, technical
    confidence, start/end in ms; locator `t=<start>,<end>` (seconds, media fragment);
  * ev-audio-<key>-incident-date / -amount : only when the speaker states them
    EXPLICITLY, cited at the timestamp of the segment that contains them. Several
    different values in the same recording -> no evidence (the agent abstains).

Never produced, on purpose: emotion, stress, hesitation, tone, credibility or any
"lie detection". The recording is a source of statements, not of judgements on
the person. The transcript is never sent to a language model by this agent.
"""

from __future__ import annotations

import re
import time
from datetime import date
from pathlib import Path
from typing import Any

from backend.multimodal.common.llm import LLMUnavailable
from backend.multimodal.common.security import slug
from backend.multimodal.compat import Evidence
from backend.multimodal.contracts import AgentReport, ClaimFile, TaskInput, Usage, err, finalize
from backend.multimodal.audio.transcribe import Segment, Transcript, audio_configured, transcribe

VERSION = "audio-agent 0.1.0"
_MONTHS = {
    "janvier": 1, "février": 2, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7,
    "août": 8, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "décembre": 12, "decembre": 12,
}
_DATE_TEXT = re.compile(r"\b(\d{1,2})(?:er)?\s+(" + "|".join(_MONTHS) + r")\s+(\d{4})\b", re.IGNORECASE)
_DATE_NUM = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")
_DATE_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_AMOUNT = re.compile(r"\b(\d{1,3}(?:[  .]\d{3})+|\d+)(?:,(\d{1,2}))?\s*(?:euros?|€|EUR)(?!\w)", re.IGNORECASE)


def audio_key(name: str) -> str:
    return slug(Path(name).stem) or "audio"


def _dates(text: str) -> list[date]:
    ymd = [(int(y), _MONTHS[m.lower()], int(d)) for d, m, y in _DATE_TEXT.findall(text)]
    ymd += [(int(y), int(m), int(d)) for d, m, y in _DATE_NUM.findall(text)]
    ymd += [(int(y), int(m), int(d)) for y, m, d in _DATE_ISO.findall(text)]
    out = []
    for y, m, d in ymd:
        try:
            out.append(date(y, m, d))
        except ValueError:  # "31 février": not a date, not guessed
            continue
    return out


def _clean(attrs: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in attrs.items() if v is not None}


def _amounts(text: str) -> list[float]:
    out = []
    for whole, cents in _AMOUNT.findall(text):
        value = float(re.sub(r"[  .]", "", whole) + (f".{cents}" if cents else ""))
        out.append(value)
    return out


def _locator(start: float, end: float) -> str:
    return f"t={start:.2f},{end:.2f}"


def _segments_with(tr: Transcript, finder) -> list[tuple[Segment, Any]]:
    hits = []
    for s in tr.segments or [Segment(0.0, tr.duration_s or 0.0, tr.text)]:
        for v in finder(s.text):
            hits.append((s, v))
    return hits


def analyze_audio(f: ClaimFile, usage: Usage) -> tuple[list[Evidence], list, dict[str, Any]]:
    name = f.original_name
    key = audio_key(name)
    art: dict[str, Any] = {"file": name, "file_id": f.file_id}
    try:
        tr = transcribe(f.path, name, usage)
    except LLMUnavailable as exc:
        art["note"] = str(exc)
        return [], [err(exc.code, str(exc), f.ref("full"), retryable=exc.retryable)], art

    art.update(model=tr.model, language_code=tr.language_code, duration_s=tr.duration_s, timestamps=tr.timestamps,
               segments=[{"start_s": s.start_s, "end_s": s.end_s, "text": s.text, "confidence": s.confidence} for s in tr.segments])
    if not tr.text:
        return [], [err("extraction_failed", "Transcription vide.", f.ref("full"))], art

    base = f.source_attrs()
    end_s = tr.duration_s or (tr.segments[-1].end_s if tr.segments else None)
    whole = _locator(0.0, end_s) if end_s else "full"
    conf = tr.confidence
    evidences = [Evidence(
        evidence_id=f"ev-audio-{key}-transcript", source_type="audio", source_ref=f.ref(whole),
        claim=(f"Transcription de la déclaration vocale {name}"
               + (f" ({len(tr.segments)} segments horodatés" if tr.timestamps else " (sans horodatage")
               + (f", {end_s:.0f} s)." if end_s else ").")),
        confidence=conf if conf is not None else 0.7,
        attributes=_clean({**base, "transcript": tr.text[:4000], "language_code": tr.language_code,
                           "transcription_confidence": conf, "start_ms": 0 if end_s else None,
                           "end_ms": int(end_s * 1000) if end_s else None}),
    )]
    errors = []

    # explicit statements only; several different values -> abstain
    for kind, finder, label in (("incident-date", _dates, "date"), ("amount", _amounts, "montant")):
        hits = _segments_with(tr, finder)
        values = {v for _, v in hits}
        if len(values) > 1:
            errors.append(err("needs_human_review", f"Plusieurs {label}s différents sont énoncés dans {name} : aucun n'est retenu.",
                              f.ref(whole), values=sorted(str(v) for v in values)))
            continue
        if not hits:
            continue
        seg, value = hits[0]
        loc = _locator(seg.start_s, seg.end_s) if tr.timestamps else whole
        attrs = {**base, "transcript": seg.text, "language_code": tr.language_code, "transcription_confidence": seg.confidence,
                 "start_ms": int(seg.start_s * 1000) if tr.timestamps else None, "end_ms": int(seg.end_s * 1000) if tr.timestamps else None}
        if kind == "incident-date":
            attrs["incident_date"] = value.isoformat()
            claim = f"La déclaration vocale énonce la date du {value.strftime('%d/%m/%Y')}."
        else:
            attrs["amount_eur"] = value
            amount = f"{value:,.2f}".replace(",", " ").replace(".", ",")
            claim = f"La déclaration vocale énonce un montant de {amount} €."
        evidences.append(Evidence(
            evidence_id=f"ev-audio-{key}-{kind}", source_type="audio", source_ref=f.ref(loc), claim=claim,
            confidence=round(min(0.9, (seg.confidence or 0.7)), 3), attributes=_clean(attrs),
        ))
    return evidences, errors, art


def run_audio_agent(inp: TaskInput) -> AgentReport:
    started = time.perf_counter()
    usage = Usage()
    evidences: list[Evidence] = []
    errors: list = []
    files: list[dict[str, Any]] = []
    for f in inp.files:
        t0 = time.perf_counter()
        evs, errs, art = analyze_audio(f, usage)
        art["latency_ms"] = round((time.perf_counter() - t0) * 1000, 2)
        files.append(art)
        evidences += evs
        errors += errs
    return finalize("audio", VERSION, inp.claim_id, evidences, errors, usage, started,
                    {"audio": files, "configured": audio_configured()}, skipped=not inp.files)
