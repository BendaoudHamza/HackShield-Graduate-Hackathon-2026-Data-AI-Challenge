"""Specialist extractors: Form, Document (TXT/PDF), and Image (SVG + Gemini Vision for JPG/PNG)."""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import Settings
from .schemas import EvidenceItem


@dataclass
class ExtractionResult:
    evidences: list[EvidenceItem] = field(default_factory=list)
    missing_files: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    has_estimate_document: bool = False
    has_image_attachment: bool = False


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "item"


def extract_form_evidences(claim_data: dict[str, Any], source_name: str = "claim.json") -> list[EvidenceItem]:
    """Extract structured evidences from the incoming claim form JSON."""
    evidences: list[EvidenceItem] = []
    incident = claim_data.get("incident") or {}

    incident_date = incident.get("date")
    if incident_date:
        evidences.append(
            EvidenceItem(
                evidence_id="ev-form-incident-date",
                source_type="form",
                source_ref=f"{source_name}#/incident/date",
                claim=f"La date du sinistre declaree est le {incident_date}.",
                confidence=1.0,
                attributes={"incident_date": str(incident_date)},
            )
        )

    incident_type = incident.get("type", "collision")
    description = incident.get("description", "")
    evidences.append(
        EvidenceItem(
            evidence_id="ev-form-incident-description",
            source_type="form",
            source_ref=f"{source_name}#/incident",
            claim=f"Sinistre de type '{incident_type}' declare : {description}",
            confidence=1.0,
            attributes={"incident_type": str(incident_type), "description": str(description)},
        )
    )

    estimated_amount = claim_data.get("estimated_amount_eur")
    if estimated_amount is None:
        estimated_amount = incident.get("estimated_amount_eur")
    if estimated_amount is not None:
        evidences.append(
            EvidenceItem(
                evidence_id="ev-form-estimated-amount",
                source_type="form",
                source_ref=f"{source_name}#/estimated_amount_eur",
                claim=f"Le montant estime declare par l'assure est de {estimated_amount} EUR.",
                confidence=1.0,
                attributes={"declared_amount_eur": float(estimated_amount)},
            )
        )

    return evidences


def _read_document_text(doc_path: Path) -> str:
    """Read plain text from .txt or real .pdf files (using pypdf)."""
    if doc_path.suffix.lower() == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(str(doc_path))
        pages = [page.extract_text() or "" for page in reader.pages]
        return "\n".join(pages).strip()
    return doc_path.read_text(encoding="utf-8", errors="replace")


def extract_document_evidences(doc_path: Path, settings: Settings | None = None) -> list[EvidenceItem]:
    """Extract key fields from a repair estimate (.txt or real .pdf)."""
    text = _read_document_text(doc_path)
    evidences: list[EvidenceItem] = []
    filename = doc_path.name

    amount_match = re.search(
        r"(?:Montant\s+total\s+TTC|Total\s+TTC|Total)\s*[:=]?\s*([0-9]+(?:[.,][0-9]+)?)\s*(?:EUR|€)",
        text,
        re.IGNORECASE,
    )
    if amount_match:
        amount_eur = float(amount_match.group(1).replace(",", "."))
        evidences.append(
            EvidenceItem(
                evidence_id="ev-pdf-estimate-amount",
                source_type="pdf",
                source_ref=f"{filename}#Montant total TTC",
                claim=f"Le devis de reparation indique un montant de {amount_eur:g} EUR TTC.",
                confidence=0.99,
                attributes={"amount_eur": amount_eur},
            )
        )

    date_match = re.search(r"Date\s+(?:du\s+devis|devis)?\s*[:=]?\s*(\d{4}-\d{2}-\d{2})", text, re.IGNORECASE)
    if date_match:
        estimate_date = date_match.group(1)
        evidences.append(
            EvidenceItem(
                evidence_id="ev-pdf-estimate-date",
                source_type="pdf",
                source_ref=f"{filename}#Date du devis",
                claim=f"Le devis de reparation est date du {estimate_date}.",
                confidence=0.99,
                attributes={"estimate_date": estimate_date},
            )
        )

    zone_match = re.search(r"Zone\s*[:=]\s*(.+)", text, re.IGNORECASE)
    if zone_match:
        zone = zone_match.group(1).strip()
        evidences.append(
            EvidenceItem(
                evidence_id="ev-pdf-estimate-zone",
                source_type="pdf",
                source_ref=f"{filename}#Zone",
                claim=f"Le devis couvre la zone : {zone}.",
                confidence=0.95,
                attributes={"zone": zone},
            )
        )

    # Fallback to Gemini extraction for free-form PDF estimates when regex finds nothing
    if not evidences and text and settings and settings.has_gemini_key:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=settings.gemini_api_key)
        prompt = (
            "Extrais les informations de ce devis de reparation automobile. Reponds en JSON : "
            '{"amount_eur": float|null, "estimate_date": "YYYY-MM-DD"|null, "zone": string|null}.\n\n'
            f"Texte du devis :\n{text[:4000]}"
        )
        resp = client.models.generate_content(
            model=settings.gemini_model,
            contents=prompt,
            config=types.GenerateContentConfig(response_mime_type="application/json"),
        )
        parsed = json.loads(resp.text or "{}")
        if parsed.get("amount_eur") is not None:
            amt = float(parsed["amount_eur"])
            evidences.append(
                EvidenceItem(
                    evidence_id="ev-pdf-estimate-amount",
                    source_type="pdf",
                    source_ref=f"{filename}#gemini-extract",
                    claim=f"Le devis de reparation indique un montant de {amt:g} EUR TTC.",
                    confidence=0.88,
                    attributes={"amount_eur": amt},
                )
            )
        if parsed.get("estimate_date"):
            evidences.append(
                EvidenceItem(
                    evidence_id="ev-pdf-estimate-date",
                    source_type="pdf",
                    source_ref=f"{filename}#gemini-extract",
                    claim=f"Le devis de reparation est date du {parsed['estimate_date']}.",
                    confidence=0.88,
                    attributes={"estimate_date": str(parsed["estimate_date"])},
                )
            )
        if parsed.get("zone"):
            evidences.append(
                EvidenceItem(
                    evidence_id="ev-pdf-estimate-zone",
                    source_type="pdf",
                    source_ref=f"{filename}#gemini-extract",
                    claim=f"Le devis couvre la zone : {parsed['zone']}.",
                    confidence=0.85,
                    attributes={"zone": str(parsed["zone"])},
                )
            )

    return evidences


def _extract_svg_image_evidence(image_path: Path) -> EvidenceItem:
    """Deterministic parser for synthetic SVG vehicle damage illustrations."""
    raw = image_path.read_text(encoding="utf-8", errors="replace")
    root = ET.fromstring(raw)

    texts: list[str] = []
    for elem in root.iter():
        tag = elem.tag.split("}")[-1].lower()
        if tag in {"title", "desc", "text"} and elem.text:
            texts.append(elem.text.strip())

    combined = " | ".join(texts)
    lower = combined.lower()

    no_damage = any(kw in lower for kw in ["sans dommage", "aucun dommage", "intact"])
    severity = "none" if no_damage else "moderate"

    zone = "vehicule"
    if "portiere avant gauche" in lower or "lateral" in lower:
        zone = "portiere avant gauche"
    elif "pare-chocs avant" in lower or "vue avant" in lower:
        zone = "pare-chocs avant"
    elif "arriere" in lower:
        zone = "arriere"

    stem_slug = _slugify(image_path.stem)
    claim_text = (
        f"L'image '{image_path.name}' ne montre aucun dommage notable sur la zone '{zone}'."
        if no_damage
        else f"L'image '{image_path.name}' montre un dommage ({severity}) sur la zone '{zone}'."
    )

    return EvidenceItem(
        evidence_id=f"ev-image-{stem_slug}",
        source_type="image",
        source_ref=f"{image_path.name}#{_slugify(zone)}",
        claim=claim_text,
        confidence=0.88 if no_damage else 0.90,
        attributes={"zone": zone, "severity": severity, "raw_labels": combined},
    )


def _extract_raster_image_with_gemini(image_path: Path, settings: Settings) -> EvidenceItem:
    """Use Gemini Vision for real JPG/PNG photos (e.g. VehiDE) when GEMINI_API_KEY is configured."""
    stem_slug = _slugify(image_path.stem)
    if not settings.has_gemini_key:
        return EvidenceItem(
            evidence_id=f"ev-image-{stem_slug}",
            source_type="image",
            source_ref=image_path.name,
            claim=f"Image raster '{image_path.name}' detectee (analyse vision en attente de cle GEMINI_API_KEY).",
            confidence=0.40,
            attributes={"zone": "unknown", "severity": "unknown", "needs_vision_api": True},
        )

    from google import genai
    from google.genai import types

    client = genai.Client(api_key=settings.gemini_api_key)
    mime = "image/png" if image_path.suffix.lower() == ".png" else "image/jpeg"
    prompt = (
        "Analyse cette photo de sinistre automobile. Reponds uniquement en JSON avec les cles: "
        '{"zone": string, "severity": "none"|"minor"|"moderate"|"severe", "summary": string, "confidence": float 0..1}.'
    )
    response = client.models.generate_content(
        model=settings.gemini_model,
        contents=[
            types.Part.from_bytes(data=image_path.read_bytes(), mime_type=mime),
            prompt,
        ],
        config=types.GenerateContentConfig(response_mime_type="application/json"),
    )
    parsed = json.loads(response.text or "{}")
    return EvidenceItem(
        evidence_id=f"ev-image-{stem_slug}",
        source_type="image",
        source_ref=image_path.name,
        claim=parsed.get("summary", f"Analyse image {image_path.name}."),
        confidence=float(parsed.get("confidence", 0.75)),
        attributes={
            "zone": parsed.get("zone", "unknown"),
            "severity": parsed.get("severity", "unknown"),
        },
    )


def run_all_extractors(
    claim_data: dict[str, Any],
    base_dir: Path,
    settings: Settings,
    source_name: str = "claim.json",
) -> ExtractionResult:
    """Run Form, Document, and Image specialist extractors on a claim dossier."""
    result = ExtractionResult()
    result.evidences.extend(extract_form_evidences(claim_data, source_name=source_name))

    attachments = claim_data.get("attachments") or []
    for item in attachments:
        if isinstance(item, dict):
            rel_path = item.get("path", "")
            declared_type = item.get("type", "")
        else:
            rel_path = str(item)
            declared_type = ""

        full_path = (base_dir / rel_path).resolve()
        if not full_path.exists():
            result.missing_files.append(rel_path)
            continue

        suffix = full_path.suffix.lower()
        try:
            if declared_type == "pdf" or suffix in {".txt", ".pdf"}:
                result.has_estimate_document = True
                result.evidences.extend(extract_document_evidences(full_path, settings=settings))
            elif declared_type == "image" or suffix in {".svg", ".jpg", ".jpeg", ".png", ".webp"}:
                result.has_image_attachment = True
                if suffix == ".svg":
                    result.evidences.append(_extract_svg_image_evidence(full_path))
                else:
                    result.evidences.append(_extract_raster_image_with_gemini(full_path, settings))
            else:
                result.errors.append(f"Type de fichier non supporte : {rel_path}")
        except Exception as exc:  # pragma: no cover - defensive error capture
            result.errors.append(f"Echec extraction sur {rel_path}: {exc}")

    return result
