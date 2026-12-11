"""The facts of a voice statement: once the audio agent has the transcript, NuExtract3 (the document model, through
Ollama) fills a template from it, the way it reads a PDF: the date and place of the accident, what happened, where
the car is damaged, the other vehicle, injuries, police.

Each fact becomes one `ev-audio-*` record, so the consistency rules compare the voice with the form and the
documents (consistency.py), and the decision reads them like any other evidence. A fact is kept only when the
statement really says it: copied values (parts, plates) must be in the transcript, and a date needs a day or a
month to be spoken (never "yesterday", which the model would have to compute).
"""

from __future__ import annotations

import json
import re
import unicodedata
from typing import Any, Protocol

from vericlaim.config import Settings
from vericlaim.documents import ExtractionError, OllamaClient
from vericlaim.evidence import Evidence

STATEMENT_CONFIDENCE = 0.7  # a fact read from a transcript: the speech model and the extraction can both be wrong
NOT_SAID = "not_said"
INCIDENT_TYPES = ["collision", "theft", "glass", "mechanical_failure"]

TEMPLATE: dict[str, Any] = {
    "incident_date": "date",
    "incident_time": "string",
    "location": "string",
    "incident_type": [*INCIDENT_TYPES, NOT_SAID],
    "damage_zone": "string",
    "damaged_parts": ["verbatim-string"],
    "other_vehicle": {"plate": "verbatim-string", "make_model": "string", "insurer": "string"},
    "injuries": ["yes", "no", NOT_SAID],
    "police_called": ["yes", "no", NOT_SAID],
}

INSTRUCTIONS = (
    "This is the transcript of a driver describing a car accident or a claim to the insurer, spoken in French, "
    "English or Arabic. Fill only what the driver says. incident_date: the date of the accident only when a day or "
    "a month is said; never compute a date from 'yesterday' or 'last week'. incident_type: collision for an "
    "accident or a scrape, theft for a stolen car or stolen parts, glass for a broken windscreen or window, "
    "mechanical_failure for a breakdown. damage_zone: where the car is damaged, e.g. 'rear left'. damaged_parts: "
    "the damaged car parts, copied as said. other_vehicle: the other car in the accident, if any. injuries and "
    "police_called: 'not_said' unless the driver says it. Return null for anything that is not said."
)


class StatementReader(Protocol):
    model: str

    def read(self, text: str) -> dict[str, Any]: ...


class OllamaStatementReader:
    """NuExtract3 through Ollama, with the statement template (the same model and settings as the documents)."""

    def __init__(self, settings: Settings) -> None:
        self.client = OllamaClient(settings)
        self.model = self.client.model

    def read(self, text: str) -> dict[str, Any]:
        reply = self.client._chat(
            [{"role": "template", "content": json.dumps(TEMPLATE)},
             {"role": "instructions", "content": INSTRUCTIONS},
             {"role": "user", "content": text}],
            timeout=self.client.settings.document_timeout_s,
        )
        content = reply.get("message", {}).get("content", "")
        try:
            answer = json.loads(content)
        except json.JSONDecodeError as exc:
            raise ExtractionError(f"the model did not answer with JSON: {content[:200]!r}") from exc
        if not isinstance(answer, dict):
            raise ExtractionError("the model answer is not a JSON object")
        return answer

    def unload(self) -> None:
        self.client.unload()


# --------------------------------------------------------------------------- from the answer to records

_MONTHS = ("janv", "fevr", "mars", "avril", "mai", "juin", "juil", "aout", "sept", "oct", "nov", "dec", "jan", "feb",
           "march", "april", "may", "june", "july", "aug", "september", "october", "november", "december")
# 2026-11-10, XXXX-11-10, or --11-10: the ISO form NuExtract3 gives when no year is said
_DATE = re.compile(r"(\d{4}|X{4}|-)-(\d{2})-(\d{2})")
_KIND_WORDS = {"collision": "a collision", "theft": "a theft", "glass": "broken glass",
             "mechanical_failure": "a breakdown"}


def _fold(value: str) -> str:
    """Lower case without accents."""
    return "".join(c for c in unicodedata.normalize("NFKD", value) if not unicodedata.combining(c)).lower()


def _said(value: str, folded_text: str) -> bool:
    """Is this copied value really in the transcript (case, accents and spaces ignored)?"""
    squash = re.sub(r"[^a-z0-9]", "", _fold(value))
    return bool(squash) and squash in re.sub(r"[^a-z0-9]", "", folded_text)


def _text(value: Any) -> str | None:
    if isinstance(value, str) and value.strip() and value.strip().lower() not in {"null", "none", "n/a", NOT_SAID}:
        return value.strip()
    return None


def _record(slug: str, path: str, claim: str, **attributes: Any) -> Evidence:
    return Evidence(evidence_id=f"ev-audio-{slug}", source_type="audio", source_ref=path,
                    confidence=STATEMENT_CONFIDENCE, claim=claim, attributes=attributes)


def statement_records(path: str, text: str, answer: dict[str, Any], model: str) -> list[Evidence]:
    """The facts the statement says, one record each. A value the transcript does not support is dropped."""
    folded = _fold(text)
    records: list[Evidence] = []

    date = _DATE.search(str(answer.get("incident_date") or ""))
    spoken = re.search(r"\d", folded) or any(m in folded for m in _MONTHS)
    if date and spoken:
        # A year nobody said is the model's guess (seen: 2010)
        year = date[1] if date[1].isdigit() and date[1] in folded else None
        month_day = f"{date[2]}-{date[3]}"
        shown = f"{year}-{month_day}" if year else f"{date[3]}/{date[2]} (no year said)"
        records.append(_record("incident-date", path, f"In the voice statement the accident happened on {shown}.",
                               incident_date=f"{year}-{month_day}" if year else None, month_day=month_day,
                               model=model))
    if time_said := _text(answer.get("incident_time")):
        records.append(_record("incident-time", path, f"The voice statement gives the time: {time_said}.",
                               time=time_said, model=model))
    if (place := _text(answer.get("location"))) and any(
            len(w) >= 3 and w in folded for w in re.findall(r"[a-z]+", _fold(place))):
        records.append(_record("location", path, f"The voice statement gives the place: {place}.",
                               location=place, model=model))
    if (kind := answer.get("incident_type")) in INCIDENT_TYPES:
        records.append(_record("incident-type", path, f"The voice statement describes {_KIND_WORDS[kind]}.",
                               incident_type=kind, model=model))

    zone = _text(answer.get("damage_zone"))
    parts = [p.strip() for p in answer.get("damaged_parts") or [] if isinstance(p, str) and _said(p, folded)]
    if zone or parts:
        said = ", ".join(filter(None, [zone, ", ".join(parts)]))
        records.append(_record("damage", path, f"In the voice statement the damage is: {said}.",
                               zone=zone, parts=parts, model=model))

    other = answer.get("other_vehicle") if isinstance(answer.get("other_vehicle"), dict) else {}
    plate = _text(other.get("plate"))
    plate = plate if plate and _said(plate, folded) else None
    make, insurer = _text(other.get("make_model")), _text(other.get("insurer"))
    if plate or make or insurer:
        named = ", ".join(filter(None, [make, f"plate {plate}" if plate else None,
                                        f"insured by {insurer}" if insurer else None]))
        records.append(_record("other-vehicle", path, f"The voice statement names another vehicle: {named}.",
                               plate=plate, make_model=make, insurer=insurer, model=model))

    for key, slug, yes, no in (("injuries", "injuries", "Someone was hurt", "Nobody was hurt"),
                               ("police_called", "police", "The police were called", "The police were not called")):
        if answer.get(key) in ("yes", "no"):
            records.append(_record(slug, path, f"{yes if answer[key] == 'yes' else no}, says the voice statement.",
                                   said=answer[key], model=model))
    return records
