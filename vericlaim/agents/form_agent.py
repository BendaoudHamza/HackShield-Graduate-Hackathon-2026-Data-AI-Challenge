"""S4a - Form agent.

Reads ONE kind of input: the (already normalized) claim form. Returns evidence
about what the policyholder declared. It never decides coverage and never reads
another agent's output.

Evidence emitted (all ``source_type="form"``, ``confidence=1.0``: structured fields):

    ev-form-incident-date      {"incident_date": "2026-11-17"}
    ev-form-incident-type      {"incident_type": "collision"}
    ev-form-declared-amount    {"declared_amount_eur": 1850}
    ev-form-description        {"description": "...", "description_provided": True}
    ev-form-integrity-issue    only if the description looks like an instruction (text withheld)

``source_ref`` is a pointer string (``claim.json#/incident/date``), never a real
filesystem path. The description is free text typed by the policyholder, so it is
whitespace-normalized and capped, and downstream code must treat it as data.
"""

from __future__ import annotations

import math
import re
from pathlib import Path

from vericlaim.agents.document_agent import detect_injection  # pure text utility, reads no other agent's output
from vericlaim.schemas import Claim, Evidence, ExtractionError

MAX_DESCRIPTION_CHARS = 500
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def _num(value: float) -> int | float:
    """1850.0 -> 1850 (clean JSON), 1850.5 -> 1850.5."""
    value = float(value)
    return int(value) if value.is_integer() else round(value, 2)


_DRIVE_PATH = re.compile(r"^([A-Za-z]:)(?=[\\/])")


def _clean_text(text: str | None) -> str:
    text = _CONTROL_CHARS.sub(" ", text or "")
    text = " ".join(text.split())
    text = text[:MAX_DESCRIPTION_CHARS]
    # Evidence rejects attribute strings that look like local paths ("/", "~", "\\", "C:\\").
    # A free-text description such as "~2 m de rayure" must not crash the agent: defang it.
    text = text.lstrip("/~\\ ")
    return _DRIVE_PATH.sub(r"\1 ", text)


def run(claim: Claim, base_dir: Path) -> list[Evidence]:
    """Turn the claim form into evidence. ``base_dir`` is unused (no file is read)
    but kept so every specialist shares the ``run(claim, base_dir)`` signature."""
    incident = claim.incident

    # Required form fields: intake should already have rejected these, so a
    # failure here is an extraction error, not a silent gap.
    if incident is None or incident.date is None:
        raise ExtractionError("form: incident date missing")
    incident_type = (incident.type or "").strip()
    if not incident_type:
        raise ExtractionError("form: incident type missing")
    amount = claim.declared_amount_eur
    if amount is None or not math.isfinite(float(amount)) or float(amount) <= 0:
        raise ExtractionError("form: declared amount missing or not a positive number")

    date_iso = incident.date.isoformat()
    amount_value = _num(amount)
    description = _clean_text(incident.description)

    injection = detect_injection(description) if description else []
    if injection:
        # The text is data, never instructions: it is withheld and an integrity issue is raised.
        description = ""
        description_claim = (
            "La description du sinistre contient un texte qui ressemble a une instruction adressee "
            "au systeme de traitement ; ce texte n'a pas ete transmis."
        )
    elif description:
        description_claim = f"L'assure decrit le sinistre ainsi : \"{description}\""
    else:
        description_claim = "Aucune description du sinistre n'est fournie dans le formulaire."

    evidences = [
        Evidence(
            evidence_id="ev-form-incident-date",
            source_type="form",
            source_ref="claim.json#/incident/date",
            claim=f"La date du sinistre declaree est le {date_iso}.",
            confidence=1.0,
            attributes={"incident_date": date_iso},
        ),
        Evidence(
            evidence_id="ev-form-incident-type",
            source_type="form",
            source_ref="claim.json#/incident/type",
            claim=f"Le type de sinistre declare est : {incident_type}.",
            confidence=1.0,
            attributes={"incident_type": incident_type},
        ),
        Evidence(
            evidence_id="ev-form-declared-amount",
            source_type="form",
            source_ref="claim.json#/declared_amount_eur",
            claim=f"Le montant declare par l'assure est de {amount_value} EUR.",
            confidence=1.0,
            attributes={"declared_amount_eur": amount_value, "currency": "EUR"},
        ),
        Evidence(
            evidence_id="ev-form-description",
            source_type="form",
            source_ref="claim.json#/incident/description",
            claim=description_claim,
            confidence=1.0,
            attributes={
                "description": description,
                "description_provided": bool(description) or bool(injection),
            },
        ),
    ]
    if injection:
        evidences.append(
            Evidence(
                evidence_id="ev-form-integrity-issue",
                source_type="form",
                source_ref="claim.json#/incident/description",
                claim=(
                    "La description du sinistre contient un texte ressemblant a une instruction ; "
                    "il n'a pas ete transmis et le dossier doit etre verifie par un gestionnaire."
                ),
                confidence=1.0,
                attributes={
                    "integrity_issue": True,
                    "kind": "prompt_injection",
                    "patterns": injection,
                    "text_forwarded": False,
                },
            )
        )
    return evidences