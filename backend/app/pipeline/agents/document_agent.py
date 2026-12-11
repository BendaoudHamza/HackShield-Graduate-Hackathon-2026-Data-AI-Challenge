"""Agent extracteur de documents — PDF, texte et OCR.

Stratégie par type de pièce :
  - PDF natif    : extraction de texte PyMuPDF (rapide, exacte) ;
  - PDF scanné   : si le texte extrait est quasi vide, rendu des pages en
    images puis OCR Tesseract (fra+eng) — l'état `low_quality` est posé si
    le PDF ne contient ni texte ni OCR exploitable ;
  - TXT/MD       : lecture directe ;
  - IMAGES       : OCR si du texte semble présent (devis photographié).

Champs de devis extraits : référence, véhicule, zones endommagées,
montant total TTC, date du devis — via motifs multilingues robustes.
"""
from __future__ import annotations

import io
import re
import time
from typing import Any

from app.pipeline.context import ClaimContext, DocumentInfo
from app.pipeline.errors import ErrorState, PipelineError
from app.schemas.evidence_store import EvidenceItem

# ------------------------------------------------------------------ motifs
AMOUNT_RE = re.compile(
    r"(?:montant\s+total\s*(?:ttc)?|total\s*(?:ttc)?|montant)\s*[:\-]?\s*"
    r"([0-9][0-9\s.,]{0,12})\s*(?:eur|euros|€)?",
    re.IGNORECASE,
)
AMOUNT_FALLBACK_RE = re.compile(r"([0-9]{3,7}(?:[.,][0-9]{2})?)\s*(?:eur|euros|€)", re.IGNORECASE)
DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")
REF_RE = re.compile(r"r[ée]f[ée]rence\s*[:\-]?\s*([A-Za-z0-9\-_/]+)", re.IGNORECASE)
VEHICLE_RE = re.compile(r"v[ée]hicule\s*[:\-]?\s*([^\n]+)", re.IGNORECASE)
ZONE_RE = re.compile(r"zone\s*[:\-]?\s*([^\n]+)", re.IGNORECASE)
DAMAGE_ZONE_KEYWORDS = {
    "aile": "aile",
    "portiere": "portière",
    "pare-choc": "pare-chocs",
    "pare choc": "pare-chocs",
    "capot": "capot",
    "coffre": "coffre",
    "toit": "toit",
    "bouclier": "pare-chocs",
    "vitre": "vitrage",
    "pare-brise": "pare-brise",
    "pneu": "pneu",
    "côté": "flanc",
    "cote": "flanc",
}


def _normalize_amount(raw: str) -> float | None:
    cleaned = raw.replace(" ", "").replace("\u202f", "").replace(",", ".")
    cleaned = re.sub(r"(?!^\.)(\.)", lambda m: "" if cleaned.count(".") > 1 else m.group(0), cleaned)
    try:
        return float(cleaned)
    except ValueError:
        return None


def extract_estimate_fields(text: str) -> dict[str, Any]:
    """Parse un devis de réparation (texte ou OCR) en champs structurés."""
    fields: dict[str, Any] = {"extraction": "regex"}
    m = AMOUNT_RE.search(text)
    if m:
        fields["amount_eur"] = _normalize_amount(m.group(1))
    if fields.get("amount_eur") is None:
        m2 = AMOUNT_FALLBACK_RE.search(text)
        if m2:
            fields["amount_eur"] = _normalize_amount(m2.group(1))
    m = DATE_RE.search(text)
    if m:
        fields["estimate_date"] = m.group(1)
    m = REF_RE.search(text)
    if m:
        fields["reference"] = m.group(1)
    m = VEHICLE_RE.search(text)
    if m:
        fields["vehicle"] = m.group(1).strip()[:120]
    zones: list[str] = []
    m = ZONE_RE.search(text)
    if m:
        zones.append(m.group(1).strip()[:160])
    for kw in DAMAGE_ZONE_KEYWORDS:
        if kw in text.lower() and DAMAGE_ZONE_KEYWORDS[kw] not in zones:
            zones.append(DAMAGE_ZONE_KEYWORDS[kw])
    if zones:
        fields["damaged_zones"] = zones
    return fields


def extract_pdf_text(path: str, max_pages: int = 20) -> tuple[str, bool]:
    """Extrait le texte d'un PDF ; retourne (texte, ocr_necessaire)."""
    import fitz  # PyMuPDF

    try:
        doc = fitz.open(path)
    except Exception as exc:
        raise PipelineError(
            ErrorState.LOW_QUALITY,
            f"PDF corrompu ou illisible : {path} ({exc.__class__.__name__})",
        ) from exc
    try:
        text_parts: list[str] = []
        for page in doc.pages(0, max_pages):
            text_parts.append(page.get_text("text"))
        text = "\n".join(text_parts).strip()
        return text, len(text) < 40
    finally:
        doc.close()


def ocr_pdf(path: str, language: str, dpi: int = 170) -> str:
    """OCR d'un PDF scanné : pages rendues en images puis Tesseract."""
    import fitz
    import pytesseract
    from PIL import Image

    parts: list[str] = []
    doc = fitz.open(path)
    try:
        for page in doc.pages(0, 10):
            pix = page.get_pixmap(dpi=dpi)
            img = Image.open(io.BytesIO(pix.tobytes("png")))
            parts.append(pytesseract.image_to_string(img, lang=language))
    finally:
        doc.close()
    return "\n".join(parts).strip()


def ocr_image(path: str, language: str) -> str:
    """OCR d'une image (PNG/JPG/rendu SVG)."""
    import pytesseract
    from PIL import Image

    img = Image.open(path)
    if img.mode != "RGB":
        img = img.convert("RGB")
    return pytesseract.image_to_string(img, lang=language).strip()


def read_document(doc: DocumentInfo, language: str) -> dict[str, Any]:
    """Retourne {'text': str, 'method': str} selon le type de pièce."""
    path = str(doc.path)
    if doc.doc_type == "pdf":
        text, needs_ocr = extract_pdf_text(path)
        if needs_ocr:
            ocr = ocr_pdf(path, language)
            if ocr:
                return {"text": ocr, "method": "ocr-pdf"}
            raise PipelineError(
                ErrorState.LOW_QUALITY,
                f"PDF inutilisable (aucun texte ni OCR exploitable) : {doc.filename}",
                {"doc_id": doc.doc_id},
            )
        return {"text": text, "method": "pymupdf"}
    if doc.doc_type in ("txt",):
        text = doc.path.read_text(encoding="utf-8", errors="replace").strip()
        if not text:
            raise PipelineError(
                ErrorState.LOW_QUALITY,
                f"Document texte vide : {doc.filename}",
                {"doc_id": doc.doc_id},
            )
        return {"text": text, "method": "utf8"}
    if doc.doc_type == "image":
        ocr = ocr_image(path, language)
        return {"text": ocr, "method": "ocr-image", "text_found": bool(ocr)}
    if doc.doc_type == "form":
        return {"text": "", "method": "json"}
    raise PipelineError(
        ErrorState.INVALID_INPUT,
        f"Type de pièce non analysable : {doc.filename}",
        {"doc_id": doc.doc_id},
    )


def process_documents(ctx: ClaimContext) -> None:
    """Analyse chaque pièce texte/PDF et écrit les preuves `ev-doc-*`."""
    started = time.perf_counter()
    from app.config import settings

    for doc in ctx.documents:
        if doc.doc_type == "image" or doc.status != "ok":
            continue
        try:
            result = read_document(doc, settings.ocr_language)
        except PipelineError as exc:
            doc.status = "unreadable"
            ctx.log(
                "document_unreadable",
                level="error",
                doc_id=doc.doc_id,
                state=exc.state.value,
                message=exc.message,
            )
            continue
        except Exception as exc:  # panne imprévue : pièce inutilisable, chaîne continue
            doc.status = "unreadable"
            ctx.log("document_crash", level="error", doc_id=doc.doc_id, error=str(exc))
            continue
        doc.ocr_text = result.get("text") or None
        doc.analysis["extraction_method"] = result.get("method")
        doc.analysis["chars"] = len(result.get("text") or "")

        # Extraction de champs de devis pour les pièces d'estimation
        role = doc.doc_id
        is_estimate = any(k in (doc.doc_id + doc.filename).lower()
                          for k in ("estimate", "devis", "repair"))
        if is_estimate and result.get("text"):
            fields = extract_estimate_fields(result["text"])
            fields["source_doc"] = doc.doc_id
            fields["source_ref"] = f"{doc.filename}#texte"
            ctx.estimate_fields.update(fields)
            amount = fields.get("amount_eur")
            if amount is not None:
                ctx.store.add_evidence(
                    EvidenceItem(
                        evidence_id="ev-doc-estimate-amount",
                        source_type="pdf" if doc.doc_type == "pdf" else "pdf",
                        source_ref=f"{doc.filename}#Montant total",
                        claim=(
                            f"Le document « {doc.filename} » indique un montant "
                            f"de {amount} EUR."
                        ),
                        confidence=0.97 if result["method"] == "pymupdf" else 0.88,
                        attributes={"amount_eur": amount, "method": result["method"]},
                    )
                )
            if fields.get("estimate_date"):
                ctx.store.add_evidence(
                    EvidenceItem(
                        evidence_id="ev-doc-estimate-date",
                        source_type="pdf",
                        source_ref=f"{doc.filename}#Date du devis",
                        claim=(
                            f"Le devis « {doc.filename} » est daté du "
                            f"{fields['estimate_date']}."
                        ),
                        confidence=0.95,
                        attributes={"estimate_date": fields["estimate_date"]},
                    )
                )
            if fields.get("damaged_zones"):
                ctx.store.add_evidence(
                    EvidenceItem(
                        evidence_id="ev-doc-estimate-zones",
                        source_type="pdf",
                        source_ref=f"{doc.filename}#Zone",
                        claim=(
                            "Le devis mentionne les zones suivantes : "
                            + ", ".join(fields["damaged_zones"])
                            + "."
                        ),
                        confidence=0.9,
                        attributes={"damaged_zones": fields["damaged_zones"]},
                    )
                )
            doc.analysis["estimate_fields"] = fields
        elif result.get("text"):
            doc.analysis["text_preview"] = result["text"][:300]

    ctx.timing("document_agent", (time.perf_counter() - started) * 1000)
    unreadable = [d.doc_id for d in ctx.documents if d.status == "unreadable"]
    ctx.log(
        "documents_analyzed",
        analyzed=sum(1 for d in ctx.documents if d.status == "ok"),
        unreadable=unreadable,
    )
