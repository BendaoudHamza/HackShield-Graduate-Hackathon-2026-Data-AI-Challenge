"""Which side of the car the customer says is damaged, read from the claim's description by a small language model
(Qwen3-VL 8B through Ollama), and written as one record the consistency audit compares with the drawings and the
documents:

    ev-form-description-side   front or rear, left or right, as the description says it (or nothing)

The regex of consistency.py only knows the words front, rear, left and right (avant, arrière, gauche, droite). The
model also reads "hit from behind", "the boot", "côté conducteur" or "I went into the car ahead", and is not fooled by
"I turned right". On 42 descriptions in English and French it gave 83 of 84 sides right and made none up; the regex
60, with 3 made up (11 Dec 2026).

The model only reads: its answer is limited to the values of SCHEMA, so an instruction written in the description can
at most change a side, which makes a contradiction and sends the claim to a person. When the model fails, the record
is written from the regex instead and the run is logged as an error; the claim is decided as before.
"""

from __future__ import annotations

import json
import time
from typing import Protocol

import httpx
from sqlalchemy.orm import Session

from vericlaim.config import Settings
from vericlaim.consistency import AXES, DESCRIPTION_SIDE, REGEX_READER, sides
from vericlaim.db import ClaimRow
from vericlaim.evidence import Evidence
from vericlaim.evidence_store import save_agent_result

SIDE_AGENT = "side_reader"
# How sure a side read by the model is: 83 of 84 on a small set written by us, so kept below 1.
MODEL_CONFIDENCE = 0.9

SYSTEM = (
    "You read the description a customer wrote in a car-insurance claim, in English or French. Say where the "
    "customer's own car is damaged, from the car's own point of view. Cars here drive on the right: the driver sits "
    "on the left, the passenger on the right. Use only what the text says or clearly implies about the customer's "
    "car; the direction a car drove in (turned right) is not a side of the damage. If the text names both front and "
    "rear, or neither, answer none on that axis; the same for left and right.")
SCHEMA = {"type": "object", "properties": {"front_rear": {"enum": ["front", "rear", "none"]},
                                           "left_right": {"enum": ["left", "right", "none"]}},
          "required": ["front_rear", "left_right"]}
_ALLOWED = {"front_rear": {"front", "rear"}, "left_right": {"left", "right"}}


class SideReadError(Exception):
    """The model could not be asked, or did not answer with the expected JSON."""


class SideModel(Protocol):
    """Anything that reads the damaged side from a description. `name` says which model it is."""

    name: str

    def read(self, text: str) -> dict[str, str]:
        """The side on each axis the text gives, for example {"front_rear": "rear"}; an axis it does not give is
        left out.
        """
        ...


class OllamaSideModel:
    """The side reader served by Ollama (VERICLAIM_SIDE_MODEL, Qwen3-VL 8B by default)."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.name = settings.side_model

    def read(self, text: str) -> dict[str, str]:
        body = {"model": self.name, "stream": False, "think": False, "format": SCHEMA,
                "keep_alive": self.settings.side_keep_alive, "options": {"temperature": 0},
                "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": text}]}
        try:
            response = httpx.post(f"{self.settings.ollama_url}/api/chat", json=body,
                                  timeout=self.settings.side_timeout_s)
            response.raise_for_status()
            answer = json.loads(response.json()["message"]["content"])
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            raise SideReadError(f"{self.name} gave no answer: {exc}") from exc
        if not isinstance(answer, dict):
            raise SideReadError(f"{self.name} did not answer with a JSON object")
        return {axis: answer[axis] for axis in AXES if answer.get(axis) in _ALLOWED[axis]}


def side_record(text: str, side: dict[str, str], reader: str, confidence: float) -> Evidence:
    """The record of the side the description gives, with who read it."""
    where = " ".join(side[axis] for axis in AXES if axis in side)
    claim = (f"The description puts the damage on the {where} of the car." if where
             else "The description does not say which side of the car is damaged.")
    return Evidence(evidence_id=DESCRIPTION_SIDE, source_type="form", source_ref="incident/description",
                    claim=claim, confidence=confidence,
                    attributes={"text": text, **{axis: side.get(axis) for axis in AXES}, "reader": reader})


def run_side_reader(session: Session, claim_id: str, model: SideModel) -> None:
    """Read the side from the claim's description (and the voice statement's transcript) and store the record. A
    claim with neither gets none.
    """
    from vericlaim.agents.audio_agent import transcript_of  # here: the audio agent imports nothing of this module

    claim = session.get(ClaimRow, claim_id)
    # The written description and, when the customer spoke it, the transcript of the voice statement.
    text = " ".join(t for t in (claim.incident_description if claim else None, transcript_of(session, claim_id)) if t)
    if not text:
        return
    started = time.time()
    try:
        record, errors = side_record(text, model.read(text), model.name, MODEL_CONFIDENCE), []
    except SideReadError as exc:
        record, errors = side_record(text, sides(text), REGEX_READER, 1.0), [str(exc)]
    save_agent_result(session, claim_id, SIDE_AGENT, [record], errors, model=model.name,
                      seconds=round(time.time() - started, 2))
