"""Classifier agent: decides the business role of each attachment and records what is missing.

Images are ``damage_photo``. Documents are sniffed for keywords (French and English) to tell a
repair estimate from a police report. The classifier also emits **absence evidences**
(``ev-form-missing-repair-estimate``, ``ev-form-missing-damage-photo``): an absence is a fact
the arbiter must be able to cite (clause C-03: missing evidence requires human review).
"""

from __future__ import annotations

from pathlib import Path

from pydantic import Field

from vericlaim.agents.files import (
    RASTER_EXTENSIONS,
    DocumentReadError,
    detect_type,
    read_document_text,
)
from vericlaim.rag.text import normalize
from vericlaim.schemas import (
    AgentOutput,
    Claim,
    ClassifiedFile,
    ErrorRecord,
    Evidence,
    FileKind,
    StrictModel,
)

AGENT = "agent.classifier"

#: Keywords (accent-free, lowercase) identifying document kinds.
ESTIMATE_KEYWORDS = ("devis", "estimate", "montant total", "total ttc", "quote", "facture")
REPORT_KEYWORDS = (
    "constat",
    "police report",
    "proces-verbal",
    "proces verbal",
    "rapport de police",
)


class ClassificationResult(StrictModel):
    """Classified attachments plus the classifier's evidences and errors."""

    files: list[ClassifiedFile] = Field(default_factory=list)
    output: AgentOutput = Field(default_factory=lambda: AgentOutput(agent=AGENT))

    def by_kind(self, kind: FileKind) -> list[ClassifiedFile]:
        """Existing files of one kind."""
        return [f for f in self.files if f.kind == kind and f.exists]


def _document_kind(path: Path) -> FileKind:
    """Sniff a document's text to find its kind (``other_document`` if unreadable)."""
    try:
        text = normalize(read_document_text(path))
    except DocumentReadError:
        return "other_document"
    if any(k in text for k in REPORT_KEYWORDS):
        return "police_report"
    if any(k in text for k in ESTIMATE_KEYWORDS):
        return "repair_estimate"
    return "other_document"


def classify_file(path: Path, name: str, declared_type: str | None = None) -> ClassifiedFile:
    """Classify one attachment (never raises)."""
    exists = path.is_file()
    detected = detect_type(path) or declared_type
    kind: FileKind = "unknown"
    if exists:
        if detected == "image":
            kind = "damage_photo"
        elif detected in ("pdf", "text"):
            kind = _document_kind(path)
        elif detected == "audio":
            kind = "audio"
    return ClassifiedFile(
        name=name,
        path=path,
        exists=exists,
        attachment_type=detected,  # type: ignore[arg-type]
        declared_type=declared_type,  # type: ignore[arg-type]
        kind=kind,
        raster=path.suffix.lower() in RASTER_EXTENSIONS,
        size_bytes=path.stat().st_size if exists else None,
    )


def classify_attachments(claim: Claim) -> ClassificationResult:
    """Classify all attachments of ``claim`` and emit inventory and absence evidences."""
    files = [
        classify_file(path, Path(a.path).name, a.declared_type)
        for a, path in zip(claim.attachments, claim.attachment_paths(), strict=True)
    ]
    errors = [
        ErrorRecord(state="low_quality", source=AGENT, message=f"unsupported file type: {f.name}")
        for f in files
        if f.exists and f.kind == "unknown"
    ]

    present = [f for f in files if f.exists]
    counts = {
        k: sum(1 for f in present if f.kind == k) for k in ("damage_photo", "repair_estimate")
    }
    evidences = [
        Evidence(
            evidence_id="ev-form-attachment-inventory",
            source_type="form",
            source_ref="claim#/attachments",
            claim=(
                f"The claim provides {len(present)} readable attachment(s) out of {len(files)} "
                f"listed: {counts['damage_photo']} damage photo(s), "
                f"{counts['repair_estimate']} repair estimate(s)."
            ),
            confidence=1.0,
            attributes={
                "listed": len(files),
                "present": len(present),
                "kinds": {f.name: f.kind for f in files},
            },
        )
    ]
    if counts["repair_estimate"] == 0:
        evidences.append(
            Evidence(
                evidence_id="ev-form-missing-repair-estimate",
                source_type="form",
                source_ref="claim#/attachments",
                claim="No repair estimate is provided with the claim.",
                confidence=1.0,
                attributes={"missing": "repair_estimate"},
            )
        )
    if counts["damage_photo"] == 0:
        evidences.append(
            Evidence(
                evidence_id="ev-form-missing-damage-photo",
                source_type="form",
                source_ref="claim#/attachments",
                claim="No photo of the damage is provided with the claim.",
                confidence=1.0,
                attributes={"missing": "damage_photo"},
            )
        )
    return ClassificationResult(
        files=files, output=AgentOutput(agent=AGENT, evidences=evidences, errors=errors)
    )
