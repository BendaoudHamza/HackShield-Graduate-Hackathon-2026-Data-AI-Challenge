"""Estimate agent: extracts amount, date and zone from a repair estimate (.txt; deterministic parsing)."""
from __future__ import annotations

import re
from pathlib import Path

from vericlaim.agents.form_agent import zone_of
from vericlaim.models import AgentError, Evidence

FIELDS = {"amount": r"Montant total TTC:\s*([\d .,]+)\s*EUR", "date": r"Date du devis:\s*(\d{4}-\d{2}-\d{2})",
          "zone": r"Zone:\s*(.+)"}


def run(path: Path) -> list[Evidence]:
    if path.suffix.lower() != ".txt":
        # shortcut: only text estimates are parsed; add a PDF text extractor when real PDFs arrive
        raise AgentError("invalid_input", f"{path.name}: unsupported estimate format {path.suffix}")
    if not path.is_file() or path.stat().st_size == 0:
        raise AgentError("low_quality", f"{path.name}: missing or empty file")
    try:
        text = path.read_text()
    except (OSError, UnicodeDecodeError) as e:
        raise AgentError("low_quality", f"{path.name}: unreadable ({type(e).__name__})") from e
    found = {k: re.search(rx, text) for k, rx in FIELDS.items()}
    missing = [k for k, m in found.items() if not m]
    if missing:
        raise AgentError("extraction_failed", f"{path.name}: fields not found: {', '.join(missing)}")
    amount = float(found["amount"].group(1).replace(" ", "").replace(",", "."))  # French decimal comma
    date, zone_text = found["date"].group(1), found["zone"].group(1).strip()

    base = "ev-pdf-" + re.sub(r"[^a-z0-9]+", "-", path.stem.lower()).strip("-")
    ref = str(path.name)
    return [
        Evidence(evidence_id=f"{base}-amount", source_type="pdf", source_ref=f"{ref}#Montant total TTC",
                 claim=f"The repair estimate total is {amount:g} EUR.", confidence=0.99, attributes={"amount_eur": amount}),
        Evidence(evidence_id=f"{base}-date", source_type="pdf", source_ref=f"{ref}#Date du devis",
                 claim=f"The repair estimate is dated {date}.", confidence=0.99, attributes={"estimate_date": date}),
        Evidence(evidence_id=f"{base}-zone", source_type="pdf", source_ref=f"{ref}#Zone",
                 claim=f"The repair estimate covers: {zone_text}.", confidence=0.99,
                 attributes={"zone_text": zone_text, "damaged_area": zone_of(zone_text)}),
    ]
