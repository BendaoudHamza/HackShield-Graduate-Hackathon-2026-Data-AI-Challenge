"""Form agent: normalises claim forms into official-contract evidences.

Supports both official layouts:
  * data/sample-claim/claim.json      (nested incident/policy, typed attachments)
  * data/synthetic-dataset/claims.json (flat policy_id, string attachments)
and tolerates missing fields or wrong types by reporting explicit errors.
No value is ever inferred from the claim_id.
"""

from __future__ import annotations

import re
import time
from datetime import date, datetime
from pathlib import PurePosixPath
from typing import Any

from backend.multimodal.compat import AgentError, Evidence
from backend.multimodal.contracts import AgentReport, TaskInput, Usage, err, finalize

VERSION = "form-agent/0.2.0"
# Contract 1.1.0 vocabulary for incident_type
CONTRACT_INCIDENT_TYPES = {"collision", "mechanical_failure", "theft", "glass", "other", "unknown"}
REPORTED_BY = {"policyholder", "third_party", "agent"}

IMAGE_EXT = {".svg", ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
DOC_EXT = {".pdf", ".txt"}
AUDIO_EXT = {".wav", ".mp3", ".m4a", ".ogg", ".flac"}

INCIDENT_TYPE_ALIASES = {
    "collision": "collision",
    "accident": "collision",
    "choc": "collision",
    "mechanical_failure": "mechanical_failure",
    "panne": "mechanical_failure",
    "panne mecanique": "mechanical_failure",
    "breakdown": "mechanical_failure",
    "theft": "theft",
    "vol": "theft",
    "glass": "glass",
    "bris de glace": "glass",
}


def _get(d: Any, *path: str) -> Any:
    for key in path:
        if not isinstance(d, dict) or key not in d:
            return None
        d = d[key]
    return d


def _first(form: dict, candidates: list[tuple[str, ...]]) -> tuple[Any, str | None]:
    """Return the first present value and its JSON pointer."""
    for path in candidates:
        value = _get(form, *path)
        if value not in (None, ""):
            return value, "/" + "/".join(path)
    return None, None


def _parse_date(value: Any) -> date | None:
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        return None
    value = value.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            pass
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def _parse_amount(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if value >= 0 else None
    if isinstance(value, str):
        cleaned = re.sub(r"[^\d,.\-]", "", value).replace(" ", "")
        if cleaned.count(",") == 1 and "." not in cleaned:
            cleaned = cleaned.replace(",", ".")
        cleaned = cleaned.replace(",", "")
        try:
            amount = float(cleaned)
        except ValueError:
            return None
        return amount if amount >= 0 else None
    return None


def _attachment_kind(declared: str | None, ref: str) -> str:
    ext = PurePosixPath(ref.replace("\\", "/")).suffix.lower()
    if ext in IMAGE_EXT:
        return "image"
    if ext in AUDIO_EXT:
        return "audio"
    if ext in DOC_EXT:
        return "document"
    if declared in {"image", "audio"}:
        return declared
    if declared in {"pdf", "document"}:
        return "document"
    return "unknown"


def normalize_attachments(raw: Any) -> tuple[list[dict[str, str]], list[str]]:
    """Return ([{ref, name, declared_type, kind}], problems)."""
    items: list[dict[str, str]] = []
    problems: list[str] = []
    if raw is None:
        return items, problems
    if not isinstance(raw, list):
        return items, [f"Liste de pièces jointes invalide (type {type(raw).__name__})."]
    for idx, entry in enumerate(raw):
        if isinstance(entry, str):
            ref, declared = entry, None
        elif isinstance(entry, dict) and isinstance(entry.get("path"), str):
            ref, declared = entry["path"], entry.get("type")
        else:
            problems.append(f"Pièce jointe n°{idx} illisible.")
            continue
        name = PurePosixPath(ref.replace("\\", "/")).name
        items.append(
            {
                "ref": ref,
                "name": name,
                "declared_type": declared if isinstance(declared, str) else "unknown",
                "kind": _attachment_kind(declared if isinstance(declared, str) else None, ref),
            }
        )
    return items, problems


def run_form_agent(inp: TaskInput) -> AgentReport:
    started = time.perf_counter()
    usage = Usage(engines_tried=["form-normalizer"])
    errors: list[AgentError] = []
    evidences: list[Evidence] = []
    warnings: list[str] = []
    base = inp.form_ref_base
    src_attrs = {"source_id": inp.form_source_id or f"form-{inp.claim_id}"}
    form = inp.form

    def ref(pointer: str) -> str:
        return f"{base}#{pointer}"

    def ev(evidence_id: str, pointer: str, claim: str, attrs: dict[str, Any], confidence: float = 1.0) -> None:
        evidences.append(Evidence(evidence_id=evidence_id, source_type="form", source_ref=ref(pointer),
                                  claim=claim, confidence=confidence, attributes={**attrs, **src_attrs}))

    if not isinstance(form, dict) or not form:
        errors.append(err("invalid_input", "Formulaire absent ou non JSON objet.", base))
        return finalize("form", VERSION, inp.claim_id, evidences, errors, usage, started)

    form_claim_id = form.get("claim_id")
    if form_claim_id is not None and form_claim_id != inp.claim_id:
        errors.append(err("invalid_input", "Le claim_id du formulaire ne correspond pas au dossier traité.", ref("/claim_id")))

    def missing(field: str, pointer: str) -> None:
        errors.append(err("invalid_input", f"Champ obligatoire absent ou invalide: {field}.", ref(pointer)))

    # Incident date ---------------------------------------------------------
    raw_date, ptr = _first(form, [("incident", "date"), ("incident_date",), ("date",)])
    parsed = _parse_date(raw_date)
    if parsed:
        ev("ev-form-incident-date", ptr, f"La date du sinistre déclarée est le {parsed.isoformat()}.",
           {"incident_date": parsed.isoformat()})
    else:
        missing("date de l'incident", ptr or "/incident/date")

    # Incident type ---------------------------------------------------------
    raw_type, ptr = _first(form, [("incident", "type"), ("incident_type",), ("type",)])
    if isinstance(raw_type, str) and raw_type.strip():
        key = raw_type.strip().lower()
        normalized = INCIDENT_TYPE_ALIASES.get(key, key if key in CONTRACT_INCIDENT_TYPES else "other")
        attrs: dict[str, Any] = {"incident_type": normalized}
        if normalized == "other" or key not in INCIDENT_TYPE_ALIASES:
            attrs["incident_type_raw"] = raw_type
        ev("ev-form-incident-type", ptr, f"Le type d'incident déclaré est « {normalized} ».", attrs,
           1.0 if key in INCIDENT_TYPE_ALIASES else 0.8)
    else:
        # never inferred from the free-text description
        warnings.append("Type d'incident non renseigné dans le formulaire (non déduit de la description).")

    # Description -----------------------------------------------------------
    raw_desc, ptr = _first(form, [("incident", "description"), ("description",)])
    if isinstance(raw_desc, str) and raw_desc.strip():
        ev("ev-form-description", ptr, "Description déclarée par l'assuré (texte rapporté, non vérifié).",
           {"incident_description": raw_desc.strip()[:2000]})
    else:
        missing("description", "/incident/description")

    # Declared amount -------------------------------------------------------
    raw_amount, ptr = _first(form, [("incident", "estimated_amount_eur"), ("estimated_amount_eur",), ("amount_eur",), ("amount",)])
    amount = _parse_amount(raw_amount)
    if amount is not None:
        ev("ev-form-declared-amount", ptr, f"Le montant estimé déclaré par l'assuré est de {amount:g} EUR.",
           {"amount_eur": amount})
    else:
        missing("montant déclaré", ptr or "/estimated_amount_eur")

    # Policy reference ------------------------------------------------------
    raw_policy, ptr = _first(form, [("policy_id",), ("policy", "policy_id")])
    if isinstance(raw_policy, str) and raw_policy.strip():
        attrs = {"policy_id": raw_policy.strip()}
        coverage = _get(form, "policy", "coverage")
        deductible = _parse_amount(_get(form, "policy", "deductible_eur"))
        if isinstance(coverage, str):
            attrs["declared_coverage"] = coverage
        if deductible is not None:
            attrs["declared_deductible_eur"] = deductible
        ev("ev-form-policy-reference", ptr, f"Le dossier référence la police {raw_policy.strip()}.", attrs)
    else:
        missing("référence de police", "/policy_id")

    # Optional context ------------------------------------------------------
    reporter = form.get("reported_by")
    if isinstance(reporter, str) and reporter.strip():
        value = reporter.strip().lower()
        ev("ev-form-reported-by", "/reported_by", f"La déclaration est faite par « {value if value in REPORTED_BY else 'unknown'} ».",
           {"reported_by": value if value in REPORTED_BY else "unknown"})
    location = _get(form, "incident", "location")
    if isinstance(location, str) and location.strip():
        ev("ev-form-incident-location", "/incident/location", f"Le lieu déclaré du sinistre est « {location.strip()} ».",
           {"location": location.strip()})
    declared_at = _parse_date(form.get("declared_at"))
    if declared_at:
        ev("ev-form-declaration-date", "/declared_at", f"La déclaration a été enregistrée le {declared_at.isoformat()}.",
           {"declared_at": declared_at.isoformat()})

    # Attachments inventory ---------------------------------------------------
    attachments, problems = normalize_attachments(form.get("attachments"))
    for p in problems:
        errors.append(err("invalid_input", p, ref("/attachments")))
    counts = {k: sum(a["kind"] == k for a in attachments) for k in ("image", "document", "audio", "unknown")}
    ev("ev-form-attachments", "/attachments",
       f"Le formulaire déclare {len(attachments)} pièce(s) jointe(s) : {counts['image']} image(s), "
       f"{counts['document']} document(s), {counts['audio']} audio.",
       {"attachment_count": len(attachments), "image_count": counts["image"],
        "repair_document_count": counts["document"], "audio_count": counts["audio"],
        "unknown_count": counts["unknown"],
        "files": [{"name": a["name"], "kind": a["kind"], "declared_type": a["declared_type"]} for a in attachments]})

    return finalize("form", VERSION, inp.claim_id, evidences, errors, usage, started,
                    artifacts={"attachments": attachments, "warnings": warnings})
