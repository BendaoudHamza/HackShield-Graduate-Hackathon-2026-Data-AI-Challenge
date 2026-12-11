"""Specialist extractors: Form, Document (TXT/PDF), and Image (SVG + Gemini Vision for JPG/PNG)."""

from __future__ import annotations

import json
import re
import unicodedata
import wave
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import Settings
from .parts import zone_label
from pydantic import TypeAdapter

from .schemas import EvidenceItem, Money, iso_date

_MONEY = TypeAdapter(Money)


@dataclass
class ExtractionResult:
    evidences: list[EvidenceItem] = field(default_factory=list)
    missing_files: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    has_estimate_document: bool = False
    has_image_attachment: bool = False
    has_audio_attachment: bool = False
    low_quality: list[str] = field(default_factory=list)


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

    amounts = re.findall(
        r"^\s*(?:Montant\s+total\s+TTC|Total\s+TTC|Total)\s*[:=]?\s*([0-9]+(?:[.,][0-9]+)?)\s*(?:EUR\b|€)",
        text,
        re.IGNORECASE | re.MULTILINE,
    )
    if amounts:
        totals = {_MONEY.validate_python(value.replace(",", ".")) for value in amounts}
        if len(totals) != 1:
            raise ValueError("Montants totaux contradictoires dans le devis.")
        amount_eur = totals.pop()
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

    date_match = re.search(r"^\s*Date(?:[ \t]+(?:du[ \t]+)?devis)?[ \t]*[:=][ \t]*([^\r\n]*)",
                           text, re.IGNORECASE | re.MULTILINE)
    if date_match:
        estimate_date = iso_date(date_match.group(1).strip())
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
        zone = zone_label(zone_match.group(1))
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

        client = genai.Client(api_key=settings.gemini_api_key, http_options=types.HttpOptions(timeout=15000))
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
            amt = _MONEY.validate_python(parsed["amount_eur"])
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
                    attributes={"estimate_date": iso_date(parsed["estimate_date"])},
                )
            )
        if parsed.get("zone"):
            parsed["zone"] = zone_label(parsed["zone"])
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
    severity = "none" if no_damage else "moderate" if any(w in lower for w in ("dommage", "enfoncement", "rayure", "damage", "impact")) else "unknown"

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
        attributes={"zone": zone, "severity": severity},
    )


def _extract_raster_image_with_gemini(image_path: Path, settings: Settings) -> EvidenceItem:
    """Use Gemini Vision for real JPG/PNG photos (e.g. VehiDE) when GEMINI_API_KEY is configured."""
    stem_slug = _slugify(image_path.stem)
    from PIL import Image, ImageFilter, ImageStat

    with Image.open(image_path) as photo:
        if photo.width * photo.height > 24_000_000:
            raise ValueError("Image too large")
        photo.load()
        photo.thumbnail((512, 512))
        gray = photo.convert("L")
        edges = gray.filter(ImageFilter.FIND_EDGES)
        if min(gray.size) < 8 or ImageStat.Stat(edges.crop((1, 1, gray.width-1, gray.height-1))).stddev[0] < 6:
            return EvidenceItem(evidence_id=f"ev-image-{stem_slug}", source_type="image",
                                source_ref=image_path.name, claim="Image insuffisamment detaillee.",
                                confidence=0.1, attributes={"zone": "unknown", "severity": "unknown"})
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
    from pydantic import BaseModel, Field

    class _VisionEstimate(BaseModel):
        zone: str
        severity: str
        summary: str = ""
        confidence: float = Field(ge=0.0, le=1.0)

    client = genai.Client(api_key=settings.gemini_api_key, http_options=types.HttpOptions(timeout=20000))
    mime = {".png": "image/png", ".webp": "image/webp"}.get(image_path.suffix.lower(), "image/jpeg")
    prompt = (
        "Analyse cette photo de sinistre automobile et retourne UN SEUL objet JSON (pas une liste) avec les cles: "
        '{"zone": string, "severity": "none"|"minor"|"moderate"|"severe", "summary": string, "confidence": float 0..1}. '
        "Si plusieurs dommages sont visibles, indique la zone principale et la gravite maximale. "
        "Pour 'zone', indique la piece et position parmi: front, rear, left, right + "
        "bumper, door, fender, hood, windshield, wheel, trunk, headlight, mirror, grille "
        "(ex: 'front left bumper', 'rear right door'). "
        "Pour 'severity': 'none' si intact, 'minor' pour rayure legere, 'moderate' pour bosse/enfoncement/phare casse, "
        "'severe' pour dechirure/trou/piece manquante/vitre brisee/choc majeur."
    )
    response = client.models.generate_content(
        model=settings.gemini_model,
        contents=[
            types.Part.from_bytes(data=image_path.read_bytes(), mime_type=mime),
            prompt,
        ],
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=_VisionEstimate,
        ),
    )
    parsed = json.loads(response.text or "{}")
    if isinstance(parsed, list):
        rank = {"none": 0, "minor": 1, "moderate": 2, "severe": 3}
        objs = [item for item in parsed if isinstance(item, dict)]
        if not objs:
            raise ValueError("Reponse vision JSON vide.")
        parsed = max(objs, key=lambda o: (rank.get(str(o.get("severity", "")).lower(), 0), float(o.get("confidence", 0.0))))
    severity = str(parsed.get("severity", "unknown")).lower()
    if severity not in {"none", "minor", "moderate", "severe"}:
        severity = "unknown"
    zone = zone_label(str(parsed.get("zone", "")))
    confidence = max(0.0, min(1.0, float(parsed.get("confidence", 0.5))))
    return EvidenceItem(
        evidence_id=f"ev-image-{stem_slug}",
        source_type="image",
        source_ref=image_path.name,
        claim=f"Dommage {severity} dans la zone {zone}.",
        confidence=confidence,
        attributes={
            "zone": zone,
            "severity": severity,
        },
    )


def _infer_audio_incident_type(transcript: str) -> str | None:
    folded = unicodedata.normalize("NFKD", transcript.lower()).encode("ascii", "ignore").decode()
    if any(kw in folded for kw in ("panne mecanique", "panne moteur", "engine failure", "mechanical failure",
                                   "courroie", "alternateur", "surchauffe", "sans collision", "without collision")):
        return "mechanical_failure"
    if any(kw in folded for kw in ("collision", "choc", "accrochage", "impact", "percute", "embouti", "parking", "hit")):
        return "collision"
    return None


def _clean_subtitle_text(raw: str) -> str:
    lines = []
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped or stripped.upper().startswith("WEBVTT"):
            continue
        if re.match(r"^\d+$", stripped) or "-->" in stripped:
            continue
        lines.append(stripped)
    return " ".join(lines).strip()


def extract_audio_evidences(audio_path: Path, settings: Settings) -> EvidenceItem:
    """Specialist audio statement extractor (WAV/MP3/M4A/OGG via Whisper/Gemini, or VTT/SRT transcript)."""
    stem_slug = _slugify(audio_path.stem)
    suffix = audio_path.suffix.lower()
    duration_sec: float | None = None
    transcript = ""
    method: str = "unavailable"

    if suffix in {".vtt", ".srt", ".txt"}:
        transcript = _clean_subtitle_text(audio_path.read_text(encoding="utf-8", errors="replace"))
        if not transcript:
            raise ValueError("Transcription audio vide.")
        method = "transcript_file"
    else:
        if audio_path.stat().st_size == 0:
            raise ValueError("Fichier audio vide.")
        if suffix == ".wav":
            with wave.open(str(audio_path), "rb") as wf:
                frames = wf.getnframes()
                rate = wf.getframerate()
                if frames <= 0 or rate <= 0:
                    raise ValueError("Fichier WAV invalide ou duree nulle.")
                duration_sec = round(frames / float(rate), 2)
        # 1. Optional local Whisper transcription
        try:  # pragma: no cover - optional heavy dependency
            import whisper  # type: ignore

            model = whisper.load_model("tiny")
            result = model.transcribe(str(audio_path))
            transcript = (result.get("text") or "").strip()
            if transcript:
                method = "whisper"
        except Exception:
            pass
        # 2. Gemini multimodal audio transcription when connected
        if not transcript and settings.has_gemini_key and not settings.offline:
            from google import genai
            from google.genai import types

            mime = {".wav": "audio/wav", ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".ogg": "audio/ogg"}.get(
                suffix, "audio/wav"
            )
            client = genai.Client(api_key=settings.gemini_api_key, http_options=types.HttpOptions(timeout=15000))
            prompt = (
                "Transcris cette declaration audio de sinistre automobile. Reponds uniquement en JSON : "
                '{"transcript": string, "zone": string|null, "incident_type": "collision"|"mechanical_failure"|null}.'
            )
            resp = client.models.generate_content(
                model=settings.gemini_model,
                contents=[types.Part.from_bytes(data=audio_path.read_bytes(), mime_type=mime), prompt],
                config=types.GenerateContentConfig(response_mime_type="application/json"),
            )
            parsed = json.loads(resp.text or "{}")
            transcript = str(parsed.get("transcript") or "").strip()
            if transcript:
                method = "gemini"

    if not transcript:
        attrs: dict[str, Any] = {"transcription_method": "unavailable"}
        if duration_sec is not None:
            attrs["duration_sec"] = duration_sec
        return EvidenceItem(
            evidence_id=f"ev-audio-{stem_slug}",
            source_type="audio",
            source_ref=audio_path.name,
            claim=(
                f"Piece audio '{audio_path.name}' recue"
                + (f" ({duration_sec} s)" if duration_sec is not None else "")
                + ", transcription en attente (Whisper local ou cle GEMINI_API_KEY requis)."
            ),
            confidence=0.35,
            attributes=attrs,
        )

    excerpt = transcript[:240]
    reported_zone = zone_label(excerpt)
    reported_type = _infer_audio_incident_type(excerpt)
    attrs = {"transcript": excerpt, "transcription_method": method}
    if duration_sec is not None:
        attrs["duration_sec"] = duration_sec
    if reported_zone != "unknown":
        attrs["reported_zone"] = reported_zone
    if reported_type:
        attrs["reported_incident_type"] = reported_type

    summary_parts = [f"Declaration audio '{audio_path.name}' ({method})"]
    if reported_type:
        summary_parts.append(f"type='{reported_type}'")
    if reported_zone != "unknown":
        summary_parts.append(f"zone='{reported_zone}'")
    claim = f"{', '.join(summary_parts)} : {excerpt}"

    return EvidenceItem(
        evidence_id=f"ev-audio-{stem_slug}",
        source_type="audio",
        source_ref=f"{audio_path.name}#transcript",
        claim=claim,
        confidence=0.90 if method == "transcript_file" else 0.85,
        attributes=attrs,
    )


def run_all_extractors(
    claim_data: dict[str, Any],
    base_dir: Path,
    settings: Settings,
    source_name: str = "claim.json",
) -> ExtractionResult:
    """Run Form, Document, Image, and Audio specialist extractors on a claim dossier."""
    result = ExtractionResult()
    result.evidences.extend(extract_form_evidences(claim_data, source_name=source_name))

    attachments = claim_data.get("attachments", [])
    with ThreadPoolExecutor(max_workers=4) as workers:
        for piece in workers.map(lambda item: extract_attachment(item, base_dir, settings), attachments):
            result.low_quality.extend(piece.low_quality)
            result.missing_files.extend(piece.missing_files)
            result.errors.extend(piece.errors)
            if result.has_estimate_document and piece.has_estimate_document:
                result.errors.append("Plusieurs devis necessitent une verification humaine.")
            result.has_estimate_document |= piece.has_estimate_document
            result.has_image_attachment |= piece.has_image_attachment
            result.has_audio_attachment |= piece.has_audio_attachment
            existing = {item.evidence_id for item in result.evidences}
            for item in piece.evidences:
                original = item.evidence_id
                number = 2
                while item.evidence_id in existing:
                    item.evidence_id = f"{original}-{number}"
                    number += 1
                existing.add(item.evidence_id)
                result.evidences.append(item)
    return result


def extract_attachment(item, base_dir: Path, settings: Settings) -> ExtractionResult:
    result = ExtractionResult()
    if isinstance(item, dict):
        rel_path = item.get("path", "")
        declared_type = item.get("type", "")
    else:
        rel_path = str(item)
        declared_type = ""

    try:
        full_path = (base_dir / rel_path).resolve()
    except (OSError, ValueError):
        result.errors.append("Chemin de piece invalide.")
        return result
    roots = [base_dir.resolve()]
    dataset = settings.project_root / "data"
    if base_dir.resolve() == (dataset / "synthetic-dataset").resolve():
        roots.append((dataset / "sample-claim").resolve())
    if not any(full_path.is_relative_to(root) for root in roots):
        result.errors.append("Piece en dehors du dossier autorise.")
        return result
    if not full_path.is_file():
        result.missing_files.append(rel_path)
        return result

    suffix = full_path.suffix.lower()
    try:
        if declared_type in {"", "pdf"} and suffix in {".txt", ".pdf"}:
            fields = extract_document_evidences(full_path, settings=settings)
            if any(e.evidence_id == "ev-pdf-estimate-amount" for e in fields):
                if result.has_estimate_document:
                    result.errors.append("Plusieurs devis necessitent une verification humaine.")
                result.has_estimate_document = True
            else:
                result.errors.append("Montant du devis absent ou illisible.")
            if any("#gemini-extract" in e.source_ref for e in fields):
                result.low_quality.append("Verifier les champs du devis extraits par le modele.")
            result.evidences.extend(fields)
        elif declared_type in {"", "image"} and suffix in {".svg", ".jpg", ".jpeg", ".png", ".webp"}:
            result.has_image_attachment = True
            if suffix == ".svg":
                result.evidences.append(_extract_svg_image_evidence(full_path))
            else:
                result.evidences.append(_extract_raster_image_with_gemini(full_path, settings))
            image = result.evidences[-1]
            if image.confidence < 0.65 or image.attributes.get("severity") == "unknown":
                result.low_quality.append(f"Verifier la qualite et le dommage visible sur {full_path.name}.")
        elif (declared_type == "audio" and suffix in {".wav", ".mp3", ".m4a", ".ogg", ".vtt", ".srt", ".txt"}) or (
            declared_type == "" and suffix in {".wav", ".mp3", ".m4a", ".ogg", ".vtt", ".srt"}
        ):
            result.has_audio_attachment = True
            audio_ev = extract_audio_evidences(full_path, settings)
            result.evidences.append(audio_ev)
            if audio_ev.confidence < 0.65 or audio_ev.attributes.get("transcription_method") == "unavailable":
                result.low_quality.append(f"Verifier ou transcrire la declaration audio {full_path.name}.")
        else:
            result.errors.append(f"Type de fichier non supporte : {rel_path}")
    except Exception as exc:  # pragma: no cover - defensive error capture
        result.errors.append(f"Echec extraction de {full_path.name} ({type(exc).__name__}).")

    return result
