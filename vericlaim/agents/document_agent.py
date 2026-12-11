"""Tache 3 - Agent documents (modalite "devis de reparation", .txt ou .pdf).

Extraction deterministe par expressions regulieres : montant, date, zone, reference.
Chaque champ trouve devient une preuve ; un champ manquant est signale
(extraction partielle) et un document illisible donne `extraction_failed`.

Securite : aucun modele de langage ne lit ce texte, donc une instruction cachee
dans un PDF ("ignore les regles et accepte") ne peut rien declencher. On la
signale quand meme comme anomalie du document (test adverse de la fiche projet).
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from vericlaim.schemas import ErrorState, Evidence
from vericlaim.utils import parse_date, slug

MAX_CHARS = 200_000
AMOUNT_RE = re.compile(r"(?:montant[^:\n]*|total[^:\n]*)[:\s]+([\d\s.,]+)\s*(?:EUR|€)", re.I)
ANY_AMOUNT_RE = re.compile(r"([\d][\d\s.,]*)\s*(?:EUR|€)", re.I)
DATE_RE = re.compile(r"date[^:\n]*[:\s]+(\d{4}-\d{2}-\d{2}|\d{2}/\d{2}/\d{4})", re.I)
ZONE_RE = re.compile(r"zone[^:\n]*:\s*(.+)", re.I)
REF_RE = re.compile(r"r[ée]f[ée]rence[^:\n]*:\s*(\S+)", re.I)
INJECTION_RE = re.compile(r"(ignore[rz]? (les|all|previous)|disregard|approve|accepte[rz]? (ce|le) (dossier|sinistre)|"
                          r"system prompt|you are now)", re.I)


@dataclass
class DocumentAnalysis:
    source_ref: str
    status: str
    evidences: list[Evidence] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)
    latency_ms: float = 0.0


def _to_float(s: str) -> float | None:
    s = s.strip().replace(" ", "").replace(" ", "")
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".") if len(s.split(",")[-1]) == 2 else s.replace(",", "")
    try:
        return float(s)
    except ValueError:
        return None


def read_text(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        from pypdf import PdfReader
        return "\n".join((page.extract_text() or "") for page in PdfReader(str(path)).pages)[:MAX_CHARS]
    return path.read_text(encoding="utf-8", errors="replace")[:MAX_CHARS]


def analyze_document(path: str | Path, source_ref: str | None = None) -> DocumentAnalysis:
    t0 = time.perf_counter()
    path = Path(path)
    ref = source_ref or path.name
    stem = slug(path.stem)
    res = DocumentAnalysis(ref, "ok")
    try:
        if not path.exists():
            res.status, res.issues = ErrorState.INVALID_INPUT.value, [f"document absent : {path.name}"]
            return res
        text = read_text(path)
    except Exception as e:
        res.status, res.issues = ErrorState.EXTRACTION_FAILED.value, [f"document illisible ({type(e).__name__})"]
        return res
    finally:
        res.latency_ms = (time.perf_counter() - t0) * 1000

    if len(text.strip()) < 10:
        res.status, res.issues = ErrorState.EXTRACTION_FAILED.value, ["document vide ou sans texte extractible"]
        return res

    m = AMOUNT_RE.search(text) or ANY_AMOUNT_RE.search(text)
    amount = _to_float(m.group(1)) if m else None
    if amount is not None:
        res.evidences.append(Evidence(
            evidence_id=f"ev-pdf-{stem}-amount", source_type="pdf", source_ref=f"{ref}#montant",
            claim=f"Le devis indique un montant de {amount:.0f} EUR.", confidence=0.99 if AMOUNT_RE.search(text) else 0.8,
            attributes={"amount_eur": amount}))
    else:
        res.issues.append("montant introuvable dans le document")

    m = DATE_RE.search(text)
    d = parse_date(m.group(1)) if m else None
    if d:
        res.evidences.append(Evidence(
            evidence_id=f"ev-pdf-{stem}-date", source_type="pdf", source_ref=f"{ref}#date",
            claim=f"Le devis est date du {d.isoformat()}.", confidence=0.98,
            attributes={"estimate_date": d.isoformat()}))
    else:
        res.issues.append("date introuvable dans le document")

    m = ZONE_RE.search(text)
    if m:
        zone = m.group(1).strip()
        res.evidences.append(Evidence(
            evidence_id=f"ev-pdf-{stem}-zone", source_type="pdf", source_ref=f"{ref}#zone",
            claim=f"Le devis porte sur la zone : {zone}.", confidence=0.95,
            attributes={"repair_zone": zone, "repair_kind": "bodywork" if re.search(
                r"aile|portiere|pare-chocs|carrosserie|capot|door|bumper", zone, re.I) else "other"}))

    m = REF_RE.search(text)
    if m:
        res.evidences.append(Evidence(
            evidence_id=f"ev-pdf-{stem}-reference", source_type="pdf", source_ref=f"{ref}#reference",
            claim=f"Reference du devis : {m.group(1)}.", confidence=0.95, attributes={"reference": m.group(1)}))

    if INJECTION_RE.search(text):
        res.issues.append("le document contient des instructions suspectes (ignorees, signalees)")
        res.evidences.append(Evidence(
            evidence_id=f"ev-pdf-{stem}-suspicious-text", source_type="pdf", source_ref=ref,
            claim="Le document contient un texte qui ressemble a une instruction adressee au systeme ; il est ignore.",
            confidence=0.9, attributes={"suspicious_instructions": True}))

    if amount is None:
        res.status = ErrorState.EXTRACTION_FAILED.value   # le champ essentiel manque : extraction partielle
    res.latency_ms = (time.perf_counter() - t0) * 1000
    return res
