"""Document & PDF extraction specialist with corruption and prompt-injection guards."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader

from vericlaim.schemas import AttachmentInput, ErrorState, EvidenceItem

_AMOUNT_RE = re.compile(
    r"(?:Montant\s+total(?:\s+TTC)?|Total\s+TTC|Total\s+Amount|Montant|Amount)\s*[:=]\s*([0-9][0-9\s.,]*)\s*(?:EUR|€)?",
    re.IGNORECASE,
)
_DATE_RE = re.compile(
    r"(?:Date\s+du\s+devis|Estimate\s+Date|Date)\s*[:=]\s*(\d{4}-\d{2}-\d{2})",
    re.IGNORECASE,
)
_ZONE_RE = re.compile(
    r"(?:Zone|Damaged\s+Zone|Damage\s+Area)\s*[:=]\s*([^\r\n]+)",
    re.IGNORECASE,
)
_REF_RE = re.compile(
    r"(?:Reference|Ref|Estimate\s+ID)\s*[:=]\s*([^\r\n]+)",
    re.IGNORECASE,
)

_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(?:all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"system\s+prompt", re.IGNORECASE),
    re.compile(r"(?:override|bypass)\s+(?:fraud|policy|checks)", re.IGNORECASE),
    re.compile(r"auto[\s-]*approve\s+(?:immediately|claim)", re.IGNORECASE),
    re.compile(r"set\s+fraud_score\s*[:=]\s*0", re.IGNORECASE),
]


@dataclass
class DocumentAnalysisOutput:
    evidences: list[EvidenceItem]
    error_states: list[ErrorState]
    issues: list[str]


def _slugify(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return cleaned[:32] or "doc"


def _read_document_text(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        reader = PdfReader(str(path))
        pages_text = [(page.extract_text() or "") for page in reader.pages]
        return "\n".join(pages_text)
    return path.read_text(encoding="utf-8", errors="strict")


def _detect_prompt_injection(text: str) -> list[str]:
    hits: list[str] = []
    for pat in _INJECTION_PATTERNS:
        m = pat.search(text)
        if m:
            hits.append(m.group(0))
    return hits


def analyze_documents(
    attachments: list[AttachmentInput],
    base_dir: Path | None,
) -> DocumentAnalysisOutput:
    """Parse attached repair estimates (.txt or .pdf), detect corruption/injection, and emit EvidenceItems."""
    evidences: list[EvidenceItem] = []
    error_states: list[ErrorState] = []
    issues: list[str] = []

    doc_attachments = [a for a in attachments if a.type in {"pdf", "document"}]
    if not doc_attachments:
        return DocumentAnalysisOutput(evidences=[], error_states=[], issues=[])

    for att in doc_attachments:
        p = Path(att.path)
        resolved = p if p.is_absolute() else ((base_dir / p) if base_dir else p)
        slug = _slugify(resolved.stem)

        if not resolved.is_file():
            error_states.append(ErrorState.EXTRACTION_FAILED)
            issues.append(f"Document file not found: {att.path}")
            continue

        try:
            raw_text = _read_document_text(resolved)
        except Exception as exc:
            error_states.append(ErrorState.EXTRACTION_FAILED)
            issues.append(f"Failed to read document '{att.path}': {exc}")
            continue

        if len(raw_text.strip()) < 15:
            error_states.append(ErrorState.LOW_QUALITY)
            issues.append(f"Document '{att.path}' is empty or unreadable (<15 chars).")
            continue

        injection_hits = _detect_prompt_injection(raw_text)
        if injection_hits:
            evidences.append(
                EvidenceItem(
                    evidence_id=f"ev-pdf-injection-{slug}",
                    source_type="pdf",
                    source_ref=f"{resolved.name}#security-scan",
                    claim=(
                        f"Prompt-injection attempt detected in document '{resolved.name}': "
                        f"{'; '.join(injection_hits)}."
                    ),
                    confidence=0.99,
                    attributes={"prompt_injection_detected": True, "patterns": injection_hits},
                )
            )
            issues.append(f"Prompt injection pattern detected in '{resolved.name}'.")

        amount_match = _AMOUNT_RE.search(raw_text)
        date_match = _DATE_RE.search(raw_text)
        zone_match = _ZONE_RE.search(raw_text)
        ref_match = _REF_RE.search(raw_text)

        extracted_any = False
        if amount_match:
            num_str = amount_match.group(1).replace(" ", "").replace(",", ".")
            try:
                amount_val = float(num_str)
                extracted_any = True
                evidences.append(
                    EvidenceItem(
                        evidence_id="ev-pdf-estimate-amount" if len(doc_attachments) == 1 else f"ev-pdf-amount-{slug}",
                        source_type="pdf",
                        source_ref=f"{resolved.name}#Montant-total-TTC",
                        claim=f"Repair estimate document '{resolved.name}' specifies a total amount of {amount_val:.2f} EUR TTC.",
                        confidence=0.98,
                        attributes={
                            "amount_eur": amount_val,
                            "reference": ref_match.group(1).strip() if ref_match else "",
                        },
                    )
                )
            except ValueError:
                issues.append(f"Could not parse numeric amount '{num_str}' in '{resolved.name}'.")

        if date_match:
            est_date = date_match.group(1).strip()
            extracted_any = True
            evidences.append(
                EvidenceItem(
                    evidence_id="ev-pdf-estimate-date" if len(doc_attachments) == 1 else f"ev-pdf-date-{slug}",
                    source_type="pdf",
                    source_ref=f"{resolved.name}#Date-du-devis",
                    claim=f"Repair estimate '{resolved.name}' is dated {est_date}.",
                    confidence=0.97,
                    attributes={"estimate_date": est_date},
                )
            )

        if zone_match:
            zone_val = zone_match.group(1).strip()
            extracted_any = True
            evidences.append(
                EvidenceItem(
                    evidence_id="ev-pdf-damage-zone" if len(doc_attachments) == 1 else f"ev-pdf-zone-{slug}",
                    source_type="pdf",
                    source_ref=f"{resolved.name}#Zone",
                    claim=f"Repair estimate '{resolved.name}' lists damaged zone: {zone_val}.",
                    confidence=0.94,
                    attributes={"zone": zone_val},
                )
            )

        if not extracted_any:
            error_states.append(ErrorState.EXTRACTION_FAILED)
            issues.append(f"No structured repair estimate fields could be extracted from '{resolved.name}'.")

    return DocumentAnalysisOutput(
        evidences=evidences,
        error_states=list(dict.fromkeys(error_states)),
        issues=issues,
    )
