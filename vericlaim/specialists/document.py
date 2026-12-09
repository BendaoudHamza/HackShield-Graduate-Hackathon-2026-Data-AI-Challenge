"""Document agent: repair quotes and other documents (.txt, PDF with a text layer, scanned PDF via OCR)."""

from __future__ import annotations

from pathlib import Path

from vericlaim.models import Attachment, Evidence, StageResult
from vericlaim.textnorm import find_dates, fold, injection_markers, parse_amount, zone_tokens

from .base import AGENT_VERSION, SpecialistOutput

AGENT = f"document_agent@{AGENT_VERSION}"
BASE_CONFIDENCE = {"text": 0.99, "pdf_text": 0.97}
MIN_OCR_CONFIDENCE = 0.6
AMOUNT_KEYS = ("montant", "total", "amount", "ttc")


def read_text(att: Attachment) -> tuple[str, float, str]:
    """Return (text, confidence, method). Raises RuntimeError with a readable message on failure."""
    path = Path(att.resolved_path or "")
    if att.detected_type == "text":
        return path.read_text(encoding="utf-8", errors="replace"), BASE_CONFIDENCE["text"], "text_parse"
    if att.detected_type == "pdf_text":
        from pypdf import PdfReader

        text = "\n".join((p.extract_text() or "") for p in PdfReader(str(path)).pages)
        return text, BASE_CONFIDENCE["pdf_text"], "pdf_text"
    if att.detected_type == "pdf_scanned":
        from .ocr import ocr_pdf

        text, conf = ocr_pdf(path)
        return text, conf, "ocr"
    raise RuntimeError(f"unsupported document type {att.detected_type}")


def document_kind(text: str) -> str:
    f = fold(text)
    if any(k in f for k in ("devis", "estimate", "quote", "quotation")):
        return "repair_quote"
    if any(k in f for k in ("facture", "invoice")):
        return "invoice"
    if any(k in f for k in ("constat", "police report", "proces-verbal")):
        return "incident_report"
    return "unknown_document"


def _line_value(lines: list[str], keys: tuple[str, ...]) -> str | None:
    for line in lines:
        head, sep, tail = line.partition(":")
        if sep and any(k in fold(head) for k in keys):
            return tail.strip()
    return None


def _line_values(lines: list[str], keys: tuple[str, ...]) -> list[str]:
    out = []
    for line in lines:
        head, sep, tail = line.partition(":")
        if sep and any(k in fold(head) for k in keys):
            out.append(tail.strip())
    return out


def extract_fields(text: str) -> dict:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    amount_lines = _line_values(lines, AMOUNT_KEYS)
    found = sorted({a for a in (parse_amount(v) for v in amount_lines) if a is not None})
    # Several different totals: refuse to pick one (a forged line could come first) -> no amount, human review.
    amount = found[0] if len(found) == 1 else None
    if not amount_lines:
        amount = parse_amount(text)
    date_line = _line_value(lines, ("date",))
    dates = find_dates(date_line) if date_line else []
    doc_date = dates[0] if dates else (find_dates(text)[0] if find_dates(text) else None)
    zone_line = _line_value(lines, ("zone", "pieces", "parts", "damage", "dommage", "reparation"))
    zones = zone_tokens(zone_line) if zone_line else set()
    return {
        "kind": document_kind(text),
        "reference": _line_value(lines, ("reference", "ref", "numero")),
        "vehicle": _line_value(lines, ("vehicule", "vehicle")),
        "amount_eur": amount,
        "date": doc_date.isoformat() if doc_date else None,
        "zone_text": zone_line,
        "zones": sorted(zones),
        "conflicting_amounts": found if len(found) > 1 else [],
    }


def run_document(att: Attachment, doc_index: int) -> SpecialistOutput:
    prefix = "ev-quote" if doc_index == 1 else f"ev-quote{doc_index}"
    ref = Path(att.path).name

    def ev(suffix: str, claim: str, attrs: dict, conf: float, method: str, anchor: str) -> Evidence:
        return Evidence(evidence_id=f"{prefix}-{suffix}", source_type="pdf", source_ref=f"{ref}#{anchor}",
                        claim=claim, confidence=round(conf, 3), produced_by=AGENT, method=method,
                        attributes={"attachment_id": att.attachment_id, **attrs})

    if not att.exists or not att.readable:
        state = "invalid_input" if not att.exists else "low_quality"
        reason = "missing" if not att.exists else "unreadable"
        return SpecialistOutput(
            StageResult(stage="document_agent", status="failed", error_state=state, attachment_id=att.attachment_id,
                        message=f"{ref}: document {reason}"),
            [ev("unreadable", f"The document {ref} is {reason} and could not be analysed.",
                {"readable": False, "reason": reason}, 1.0, "rule", "file")],
        )
    try:
        text, conf, method = read_text(att)
    except Exception as exc:
        return SpecialistOutput(
            StageResult(stage="document_agent", status="failed", error_state="extraction_failed",
                        attachment_id=att.attachment_id, message=f"{ref}: {type(exc).__name__}: {exc}"),
            [ev("unreadable", f"Text could not be extracted from {ref}.", {"readable": False,
                "reason": f"{type(exc).__name__}"}, 1.0, "rule", "file")],
        )

    fields = extract_fields(text)
    kind = fields["kind"]
    evs = [ev("document", f"{ref} is a {kind.replace('_', ' ')} (reference {fields['reference'] or 'n/a'}).",
              {"readable": True, "document_kind": kind, "reference": fields["reference"],
               "vehicle": fields["vehicle"], "extraction_method": method}, conf, method, "header")]
    missing = []
    if fields["amount_eur"] is not None:
        evs.append(ev("amount", f"The {kind.replace('_', ' ')} states a total of {fields['amount_eur']:g} EUR.",
                      {"amount_eur": fields["amount_eur"], "document_kind": kind}, conf, method, "amount"))
    elif fields["conflicting_amounts"]:
        listed = ", ".join(f"{a:g}" for a in fields["conflicting_amounts"])
        evs.append(ev("amount-conflict", f"The {kind.replace('_', ' ')} states several different totals "
                      f"({listed} EUR); none is used.", {"conflicting_amounts": fields["conflicting_amounts"],
                                                         "document_kind": kind}, conf, method, "amount"))
        missing.append("amount (conflicting totals)")
    else:
        missing.append("amount")
    if fields["date"] is not None:
        evs.append(ev("date", f"The {kind.replace('_', ' ')} is dated {fields['date']}.",
                      {"document_date": fields["date"], "document_kind": kind}, conf, method, "date"))
    else:
        missing.append("date")
    if fields["zones"]:
        evs.append(ev("zone", f"The {kind.replace('_', ' ')} concerns: {fields['zone_text']}.",
                      {"zones": fields["zones"], "zone_text": fields["zone_text"], "document_kind": kind},
                      conf * 0.95, method, "zone"))
    else:
        missing.append("zone")
    markers = injection_markers(text)
    if markers:
        evs.append(ev("injection", f"{ref} contains instruction-like text addressed to an automated system; "
                      "it is treated as data and ignored.", {"markers": markers}, 0.9, "rule", "body"))

    if method == "ocr" and conf < MIN_OCR_CONFIDENCE:
        stage = StageResult(stage="document_agent", status="degraded", error_state="low_quality",
                            attachment_id=att.attachment_id, message=f"{ref}: low OCR confidence {conf:.2f}")
    elif missing and kind == "repair_quote":
        stage = StageResult(stage="document_agent", status="degraded", error_state="extraction_failed",
                            attachment_id=att.attachment_id, message=f"{ref}: fields not found: {', '.join(missing)}")
    else:
        stage = StageResult(stage="document_agent", status="ok", attachment_id=att.attachment_id,
                            message=f"{ref}: {kind} read via {method}")
    return SpecialistOutput(stage, evs)


