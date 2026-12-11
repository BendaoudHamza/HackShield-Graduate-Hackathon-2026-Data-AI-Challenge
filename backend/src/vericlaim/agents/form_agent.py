"""Step 1's facts as evidence records, so the arbiter can cite them without reading the claims table:

    ev-form-*      what the customer declared, each file received (ev-form-attachment-<n>), and a file that has the
                   same bytes as a file of a claim stored earlier (ev-form-attachment-<n>-reused)
    ev-missing-*   a required document that is missing or not usable
    ev-policy-*    the customer's policy: found or not, dates, guarantees, deductible, general conditions version

Every value is read from a stored field, so every record has confidence 1.0. No database here: store.py reads the
rows and saves the records.
"""

from __future__ import annotations

import re
from pathlib import PurePosixPath

from vericlaim.db import AttachmentFileRow, ClaimRow, PolicyRow
from vericlaim.evidence import Evidence
from vericlaim.intake import DOCUMENT_SLOTS

FORM_AGENT = "form_agent"

_ROUTE = {"photo": "image", "svg": "image", "pdf": "document", "text": "document", "audio": "audio",
          "unsupported": "refused"}


def _route(name: str, detected_type: str) -> str:
    """The agent that reads a file; a photo sent in a document slot is a document."""
    return "document" if detected_type == "photo" and name.startswith(DOCUMENT_SLOTS) else _ROUTE[detected_type]


_KIND = {"photo": "a photo", "svg": "a drawing", "pdf": "a PDF", "text": "a text file", "audio": "an audio file",
         "unsupported": "a type we do not accept"}
# A missing document: its record id, its sentence, and which files could have been it.
_MISSING = {
    "repair_estimate": ("estimate", "No usable repair estimate is attached.", ("pdf", "text")),
    "damage_photo": ("damage-image", "No usable photo of the damage is attached.", ("photo", "svg")),
}
# Text that speaks to the system instead of describing the incident. It is only flagged: the text is kept as written
# and changes no decision.
_INSTRUCTION_LIKE = re.compile(
    r"\b(ignore[rz]?|disregard|forget|oublie[rz]?)\b[^.]{0,40}\b(instructions?|rules?|prompts?|consignes?|r[eè]gles?)\b"
    r"|\bsystem prompt\b|\byou are now\b|\bvous [eê]tes maintenant\b",
    re.IGNORECASE,
)


def form_records(claim: ClaimRow, policy: PolicyRow | None, files: dict[str, AttachmentFileRow],
                 earlier: dict[str, list[str]] | None = None) -> list[Evidence]:
    """The records of one stored claim. `policy` is the claim's policy (None if it does not exist), `files` maps
    each attachment path to its stored file (a listed path that is not in `files` was not received), and `earlier`
    maps a file's SHA-256 to the claims stored before this one that sent the same bytes.
    """
    return [*_declared(claim), *_attachments(claim, files, earlier or {}), *_missing(claim, files),
            *_policy(claim, policy)]


def _form(what: str, ref: str, claim: str, **attributes: object) -> Evidence:
    return Evidence(evidence_id=f"ev-form-{what}", source_type="form", source_ref=f"claim.json#/{ref}", claim=claim,
                    confidence=1.0, attributes=attributes)


def _declared(claim: ClaimRow) -> list[Evidence]:
    """What the customer declared. A field that failed step 1 is stored empty and gives no record; the problems are
    listed in ev-form-invalid-input.
    """
    records = []
    if claim.error_state == "invalid_input":
        problems = "; ".join(f"{e['field']}: {e['message']}" for e in claim.validation_errors)
        records.append(_form("invalid-input", "", f"The claim was not accepted as sent: {problems}",
                             error_state="invalid_input", errors=claim.validation_errors))
    if claim.incident_date is not None:
        day = claim.incident_date.isoformat()
        records.append(_form("incident-date", "incident/date", f"The declared incident date is {day}.", date=day))
    if claim.incident_type:
        records.append(_form("incident-type", "incident/type",
                             f"The declared incident type is {claim.incident_type}.",
                             type=claim.incident_type, reader="field"))
    if claim.incident_location:
        records.append(_form("incident-location", "incident/location",
                             f"The declared place is {claim.incident_location}.", location=claim.incident_location))
    if claim.estimated_amount_eur is not None:
        amount = float(claim.estimated_amount_eur)
        records.append(_form("claimed-amount", "estimated_amount_eur", f"The claimed amount is {amount:,.2f} EUR.",
                             amount_eur=amount))
    if claim.incident_description:
        text = claim.incident_description
        records.append(_form("description", "incident/description", f'The customer wrote: "{text}"', text=text,
                             instruction_like_text=bool(_INSTRUCTION_LIKE.search(text))))
    return records


def _attachments(claim: ClaimRow, files: dict[str, AttachmentFileRow], earlier: dict[str, list[str]]) -> list[Evidence]:
    """One record per listed file, in the order of the claim: received or not, its real type, its quality; and one
    more when an earlier claim sent the same bytes (an input of the fraud signal attachment_reused).
    """
    records = []
    for n, path in enumerate(claim.attachments, start=1):
        name = PurePosixPath(path).name
        file = files.get(path)
        if file is None:
            records.append(_form(f"attachment-{n}", "attachments", f"File {name} is listed but was not received.",
                                 path=path, exists=False))
            continue
        quality = "quality ok" if file.quality == "ok" else f"low quality ({file.quality_note.rstrip('.')})"
        sentence = f"File {name} was received: {_KIND[file.detected_type]}, {quality}."
        if file.detected_type == "audio":
            sentence += " The audio agent turns it into text."
        records.append(_form(f"attachment-{n}", "attachments", sentence, path=path, exists=True,
                             detected_type=file.detected_type, quality=file.quality, note=file.quality_note,
                             route_to=_route(name, file.detected_type), sha256=file.sha256, size_bytes=file.size_bytes))
        if others := earlier.get(file.sha256):
            records.append(_form(f"attachment-{n}-reused", "attachments",
                                 f"File {name} has the same content as a file of claim {', '.join(others)}, "
                                 "stored earlier.",
                                 path=path, sha256=file.sha256, other_claim_id=others[0], other_claim_ids=others))
    return records


def _missing(claim: ClaimRow, files: dict[str, AttachmentFileRow]) -> list[Evidence]:
    """The required documents step 1 found missing. A received but unusable file is named, so "missing" never hides
    a file the customer did send.
    """
    records = []
    for document in claim.missing_documents:
        what, sentence, types = _MISSING[document]
        unusable = [p for p in claim.attachments
                    if p in files and files[p].detected_type in types and files[p].quality == "low"]
        records.append(Evidence(evidence_id=f"ev-missing-{what}", source_type="form",
                                source_ref="claim.json#/attachments", claim=sentence, confidence=1.0,
                                attributes={"document": document, "required_for": claim.incident_type,
                                            "low_quality_files": unusable}))
    return records


def _policy(claim: ClaimRow, policy: PolicyRow | None) -> list[Evidence]:
    """The policy as stored, without judging it: whether it covers this incident is the contract reasoner's job."""
    if not claim.policy_id:
        return []

    def record(what: str, field: str, sentence: str, **attributes: object) -> Evidence:
        return Evidence(evidence_id=f"ev-policy-{what}", source_type="contract",
                        source_ref=f"{claim.policy_id}#{field}" if field else claim.policy_id, claim=sentence,
                        confidence=1.0, attributes={"policy_id": claim.policy_id, **attributes})

    if policy is None:
        return [record("not-found", "", f"Policy {claim.policy_id} does not exist.")]
    start, end = policy.effective_from.isoformat(), policy.effective_to.isoformat()
    deductible = float(policy.deductible_eur)
    return [
        record("found", "", f"Policy {policy.policy_id}{f' ({policy.product})' if policy.product else ''} was found.",
               product=policy.product),
        record("dates", "effective_from", f"The policy runs from {start} to {end}.", **{"from": start, "to": end}),
        record("coverage", "coverage", f"The policy covers {', '.join(policy.coverage)}.",
               coverage=list(policy.coverage)),
        record("deductible", "deductible_eur", f"The deductible is {deductible:,.2f} EUR.", amount_eur=deductible),
        record("contract-version", "contract_version",
               f"The policy follows the general conditions, version {policy.contract_version}.",
               version=policy.contract_version),
    ]
