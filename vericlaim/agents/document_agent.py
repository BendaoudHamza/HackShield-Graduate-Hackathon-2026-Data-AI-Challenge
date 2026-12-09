"""Agent document : extrait les champs d'un devis / facture (PDF ou texte).

Extraction deterministe par expressions regulieres (tracable, reproductible, sans cout).
Chaque champ extrait garde sa ligne source dans `source_ref`.
"""

from __future__ import annotations

import re
from pathlib import Path

from ..models import Attachment, ErrorState, Evidence, PipelineIssue
from ..text_utils import extract_zones, normalize, parse_date, slug

AMOUNT_RE = re.compile(
    r"(montant\s+total(?:\s+ttc)?|total\s+ttc|total\s+amount|total)\s*[:=]?\s*"
    r"(?P<amount>\d[\d\s.,]*\d|\d)\s*(eur|euros?|€)",
    re.IGNORECASE,
)
DATE_LINE_RE = re.compile(r"(date(?:\s+du\s+devis)?|date\s+of\s+estimate|issued)\s*[:=]\s*(?P<date>[\d/-]{8,10})",
                          re.IGNORECASE)
ZONE_RE = re.compile(r"^(zone|zones|pieces|parts|damaged area)\s*[:=]\s*(?P<zone>.+)$", re.IGNORECASE | re.MULTILINE)
REF_RE = re.compile(r"^(reference|ref)\s*[:=]\s*(?P<ref>.+)$", re.IGNORECASE | re.MULTILINE)


def read_text(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        from pypdf import PdfReader  # import local : dependance optionnelle

        reader = PdfReader(str(path))
        return "\n".join((page.extract_text() or "") for page in reader.pages)
    raw = path.read_bytes()
    if b"\x00" in raw[:1024]:
        raise ValueError("contenu binaire inattendu")
    return raw.decode("utf-8", errors="strict")


def _parse_amount(s: str) -> float:
    s = s.replace(" ", "").replace(" ", "")
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".")
    return float(s)


def _line_of(text: str, start: int) -> str:
    line = text[: start].count("\n") + 1
    return f"L{line}"


def run(attachments: list[Attachment]) -> tuple[list[Evidence], list[PipelineIssue]]:
    evidences: list[Evidence] = []
    issues: list[PipelineIssue] = []

    for att in attachments:
        if att.kind not in ("pdf", "text") or not att.exists:
            continue
        path = Path(att.path)
        name = path.name
        base = f"ev-pdf-{slug(path.stem)}"
        try:
            text = read_text(path)
        except Exception as exc:  # fichier corrompu, encodage, PDF chiffre...
            issues.append(PipelineIssue(state=ErrorState.LOW_QUALITY, step="document_agent",
                                        message=f"Document illisible ({exc.__class__.__name__}).",
                                        source_ref=name))
            continue
        if len(text.strip()) < 20:
            issues.append(PipelineIssue(state=ErrorState.LOW_QUALITY, step="document_agent",
                                        message="Document vide ou quasi vide.", source_ref=name))
            continue

        norm = normalize(text)
        doc_type = ("repair_estimate" if any(k in norm for k in ("devis", "estimate", "quote"))
                    else "invoice" if any(k in norm for k in ("facture", "invoice")) else "other")
        evidences.append(Evidence(
            evidence_id=f"{base}-type", source_type="pdf", source_ref=f"{name}#L1",
            claim=f"Le document {name} est identifie comme : {doc_type}.",
            confidence=0.95 if doc_type != "other" else 0.5,
            attributes={"kind": "document_type", "document_type": doc_type},
        ))

        found = 0
        m = AMOUNT_RE.search(text)
        if m:
            try:
                amount = _parse_amount(m.group("amount"))
                evidences.append(Evidence(
                    evidence_id=f"{base}-amount", source_type="pdf",
                    source_ref=f"{name}#{_line_of(text, m.start())}",
                    claim=f"Le document {name} indique un montant total de {amount:g} EUR.",
                    confidence=0.99, attributes={"kind": "estimate_amount", "amount_eur": amount},
                ))
                found += 1
            except ValueError:
                pass

        m = DATE_LINE_RE.search(text)
        if m and parse_date(m.group("date")):
            d = parse_date(m.group("date"))
            evidences.append(Evidence(
                evidence_id=f"{base}-date", source_type="pdf",
                source_ref=f"{name}#{_line_of(text, m.start())}",
                claim=f"Le document {name} est date du {d.isoformat()}.",
                confidence=0.97, attributes={"kind": "estimate_date", "date": d.isoformat()},
            ))
            found += 1

        m = ZONE_RE.search(text)
        if m:
            zone_text = m.group("zone").strip()
            evidences.append(Evidence(
                evidence_id=f"{base}-zone", source_type="pdf",
                source_ref=f"{name}#{_line_of(text, m.start())}",
                claim=f"Le document {name} porte sur la zone : {zone_text}.",
                confidence=0.95,
                attributes={"kind": "estimate_zone", "text": zone_text,
                            "zones": sorted(extract_zones(zone_text))},
            ))
            found += 1

        if found < 3:
            missing = [k for k, ok in (("montant", AMOUNT_RE.search(text)), ("date", DATE_LINE_RE.search(text)),
                                       ("zone", ZONE_RE.search(text))) if not ok]
            issues.append(PipelineIssue(state=ErrorState.EXTRACTION_FAILED, step="document_agent",
                                        message=f"Extraction partielle de {name} : champ(s) absent(s) {missing}.",
                                        source_ref=name))
    return evidences, issues
