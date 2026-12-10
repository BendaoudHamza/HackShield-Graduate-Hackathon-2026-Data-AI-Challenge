"""Deterministic parser for the synthetic text repair estimate."""

import re
import unicodedata
from datetime import date
from pathlib import Path

from vericlaim.schemas.claim import IngestionError, RepairEstimateData

_AMOUNT_RE = re.compile(r"^\s*([0-9]+(?:[.,][0-9]+)?)\s*(?:EUR|€)?\s*$", re.IGNORECASE)
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _normalize_key(key: str) -> str:
    decomposed = unicodedata.normalize("NFKD", key)
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(stripped.lower().split())


def _fail(message: str, ref: str) -> IngestionError:
    return IngestionError("extraction_failed", message, source_ref=ref)


def parse_repair_estimate(
    estimate_path: Path | str, *, source_ref: str | None = None
) -> RepairEstimateData:
    path = Path(estimate_path)
    ref = source_ref or path.name

    if not path.exists() or not path.is_file():
        raise IngestionError("invalid_input", "Repair estimate file not found.", source_ref=ref)

    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise _fail(f"Repair estimate could not be read: {exc}", ref) from exc

    if b"\x00" in raw:
        raise _fail("Repair estimate appears to be binary, not text.", ref)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise _fail("Repair estimate is not valid UTF-8 text.", ref) from exc
    if not text.strip():
        raise _fail("Repair estimate is empty.", ref)

    fields: dict[str, str] = {}
    for line in text.splitlines():
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        fields.setdefault(_normalize_key(key), value.strip())

    reference = fields.get("reference", "")
    vehicle = fields.get("vehicule") or None
    zone = fields.get("zone", "")
    amount_raw = next(
        (fields[k] for k in ("montant total ttc", "montant ttc", "montant") if k in fields), None
    )
    date_raw = fields.get("date du devis")

    missing = [
        name
        for name, value in (
            ("reference", reference),
            ("zone", zone),
            ("montant total ttc", amount_raw),
            ("date du devis", date_raw),
        )
        if not value
    ]
    if missing:
        raise _fail(f"Missing required estimate fields: {missing}", ref)

    match = _AMOUNT_RE.match(amount_raw)
    if not match:
        raise _fail(f"Malformed estimate amount: {amount_raw!r}", ref)
    amount = float(match.group(1).replace(",", "."))
    if amount <= 0:
        raise _fail("Estimate amount must be greater than zero.", ref)

    if not _ISO_DATE_RE.match(date_raw):
        raise _fail(f"Estimate date must be ISO YYYY-MM-DD: {date_raw!r}", ref)
    try:
        estimate_date = date.fromisoformat(date_raw)
    except ValueError as exc:
        raise _fail(f"Invalid estimate calendar date: {date_raw!r}", ref) from exc

    return RepairEstimateData(
        source_ref=ref,
        reference=reference,
        vehicle_model=vehicle,
        damaged_zone=zone,
        amount_eur=amount,
        estimate_date=estimate_date,
    )
