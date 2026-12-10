"""Frontière partagée d'intégration : normalise les sorties multimodales vers EvidenceStore."""

from collections.abc import Sequence
from pathlib import Path
import re
import unicodedata
from typing import Any

from vericlaim.schemas.claim import IngestionError
from vericlaim.schemas.evidence import ConsistencyReport, Evidence, EvidenceStore
from vericlaim.schemas.multimodal_contracts import ImageAnalysisOutput, PDFAnalysisOutput

_PDF_FIELD_MAP: dict[str, str] = {
    "reference": "ev-pdf-estimate-reference",
    "damaged_zone": "ev-pdf-estimate-zone",
    "amount_eur": "ev-pdf-estimate-amount",
    "estimate_date": "ev-pdf-estimate-date",
}


def _slugify(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    ascii_text = "".join(c for c in decomposed if not unicodedata.combining(c)).lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")
    return slug or "item"


def _unique_evidence_id(base_id: str, used_ids: set[str]) -> str:
    candidate = base_id
    suffix = 2
    while candidate in used_ids:
        candidate = f"{base_id}-{suffix}"
        suffix += 1
    used_ids.add(candidate)
    return candidate


class EvidenceAdapter:
    """Convertit ImageAnalysisOutput et PDFAnalysisOutput en preuves validées pour EvidenceStore."""

    def __init__(self, *, low_confidence_threshold: float = 0.5) -> None:
        if isinstance(low_confidence_threshold, bool) or not (0.0 <= low_confidence_threshold <= 1.0):
            raise ValueError("low_confidence_threshold doit être dans [0.0, 1.0].")
        self._low_confidence_threshold = float(low_confidence_threshold)

    def adapt_image(
        self,
        output: ImageAnalysisOutput,
        *,
        existing_ids: set[str] | None = None,
    ) -> tuple[list[Evidence], list[str]]:
        if not isinstance(output, ImageAnalysisOutput):
            raise IngestionError("invalid_input", "Un ImageAnalysisOutput valide est requis.")

        used = set(existing_ids or ())
        issues: list[str] = []

        if output.status in ("failed", "unsupported"):
            detail = output.error_message or output.summary
            issues.append(f"Analyse image indisponible ({output.source_ref}, {output.status}) : {detail}")
            return [], issues

        stem = Path(output.source_ref.split("#", 1)[0]).stem
        ev_id = _unique_evidence_id(f"ev-image-{_slugify(stem)}", used)
        zone_slug = _slugify(output.vehicle_zone)
        source_ref = (
            output.source_ref if "#" in output.source_ref else f"{output.source_ref}#{zone_slug}"
        )

        attrs: dict[str, Any] = {
            "zone": output.vehicle_zone,
            "damage_detected": output.detected_damage,
            "severity": output.severity,
            "image_status": output.status,
            "is_synthetic_fixture": output.is_synthetic_fixture,
            "model_name": output.model_name,
            "model_version": output.model_version,
        }
        if output.damage_type is not None:
            attrs["damage_type"] = output.damage_type
        if output.bounding_boxes:
            attrs["bounding_boxes"] = [box.model_dump() for box in output.bounding_boxes]
        if "image_format" in output.extraction_metadata:
            attrs["image_format"] = output.extraction_metadata["image_format"]
        if "visual_cues" in output.extraction_metadata:
            attrs["visual_cues"] = list(output.extraction_metadata["visual_cues"])

        evidence = Evidence(
            evidence_id=ev_id,
            source_type="image",
            source_ref=source_ref,
            claim=output.summary,
            confidence=output.confidence,
            attributes=attrs,
        )

        if output.status == "uncertain" or output.confidence < self._low_confidence_threshold:
            issues.append(
                f"Analyse image incertaine ou de faible confiance ({output.source_ref}, "
                f"confiance={output.confidence:.2f})."
            )
        issues.extend(output.warnings)
        return [evidence], issues

    def adapt_pdf(
        self,
        output: PDFAnalysisOutput,
        *,
        existing_ids: set[str] | None = None,
    ) -> tuple[list[Evidence], list[str]]:
        if not isinstance(output, PDFAnalysisOutput):
            raise IngestionError("invalid_input", "Un PDFAnalysisOutput valide est requis.")

        used = set(existing_ids or ())
        issues: list[str] = []

        if output.status in ("failed", "unsupported", "empty", "scanned_ocr_required"):
            reason = "; ".join(output.errors) if output.errors else f"statut={output.status}"
            issues.append(f"Extraction documentaire indisponible ({output.source_ref}) : {reason}")
            return [], issues

        fields_by_name = {f.field_name: f for f in output.extracted_fields}
        doc_format = str(output.extraction_metadata.get("document_format", "pdf"))
        evidences: list[Evidence] = []

        for field in output.extracted_fields:
            if field.field_name == "vehicle_model" and "reference" in fields_by_name:
                continue

            base_id = _PDF_FIELD_MAP.get(field.field_name, f"ev-pdf-{_slugify(field.field_name)}")
            ev_id = _unique_evidence_id(base_id, used)

            attrs: dict[str, Any] = {
                field.field_name: field.value,
                "document_type": output.document_type,
                "document_format": doc_format,
                "parser_name": output.parser_name,
                "parser_version": output.parser_version,
                "ocr_applied": output.ocr_applied,
            }
            if field.page_number is not None:
                attrs["page_number"] = field.page_number
            if field.field_name == "reference" and "vehicle_model" in fields_by_name:
                attrs["vehicle_model"] = fields_by_name["vehicle_model"].value

            claim_text = self._format_pdf_claim(field.field_name, field.value, output.document_type)
            evidences.append(
                Evidence(
                    evidence_id=ev_id,
                    source_type="pdf",
                    source_ref=field.source_ref,
                    claim=claim_text,
                    confidence=field.confidence,
                    attributes=attrs,
                )
            )

        if output.missing_fields:
            issues.append(
                f"Champs manquants lors de l'extraction ({output.source_ref}) : "
                f"{', '.join(output.missing_fields)}."
            )
        elif output.status == "partial":
            issues.append(f"Extraction documentaire partielle ({output.source_ref}).")
        issues.extend(output.warnings)
        return evidences, issues

    def merge_into_store(
        self,
        store: EvidenceStore,
        *,
        image_outputs: Sequence[ImageAnalysisOutput] = (),
        pdf_outputs: Sequence[PDFAnalysisOutput] = (),
    ) -> EvidenceStore:
        """Intègre sans mutation les sorties multimodales dans un EvidenceStore validé."""
        if not isinstance(store, EvidenceStore):
            raise IngestionError("invalid_input", "Un EvidenceStore valide est requis.")

        merged_evidences = [ev.model_copy(deep=True) for ev in store.evidences]
        used_ids = {ev.evidence_id for ev in merged_evidences}
        merged_issues = list(store.consistency.issues)

        for img_out in image_outputs:
            evs, img_issues = self.adapt_image(img_out, existing_ids=used_ids)
            for ev in evs:
                used_ids.add(ev.evidence_id)
                merged_evidences.append(ev)
            for msg in img_issues:
                if msg not in merged_issues:
                    merged_issues.append(msg)

        for pdf_out in pdf_outputs:
            evs, pdf_issues = self.adapt_pdf(pdf_out, existing_ids=used_ids)
            for ev in evs:
                used_ids.add(ev.evidence_id)
                merged_evidences.append(ev)
            for msg in pdf_issues:
                if msg not in merged_issues:
                    merged_issues.append(msg)

        status = store.consistency.status
        if merged_issues and status == "consistent":
            status = "ambiguous"

        return EvidenceStore(
            claim_id=store.claim_id,
            domain=store.domain,
            evidences=merged_evidences,
            fraud=store.fraud.model_copy(deep=True),
            consistency=ConsistencyReport(status=status, issues=merged_issues),
        )

    @staticmethod
    def _format_pdf_claim(field_name: str, value: Any, document_type: str) -> str:
        if field_name == "reference":
            return f"Le devis porte la reference {value}."
        if field_name == "damaged_zone":
            return f"Le devis concerne la zone : {value}."
        if field_name == "amount_eur":
            num = float(value)
            return f"Le devis de reparation indique un montant de {num:g} EUR TTC."
        if field_name == "estimate_date":
            return f"Le devis est date du {value}."
        return f"Le document ({document_type}) indique {field_name} : {value}."
