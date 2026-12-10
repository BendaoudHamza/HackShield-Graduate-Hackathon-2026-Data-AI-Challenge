"""Tests partagés pour la frontière EvidenceAdapter (Salim <-> Yassir)."""

from vericlaim.adapters import EvidenceAdapter
from vericlaim.schemas import (
    BoundingBox,
    ConsistencyReport,
    Evidence,
    EvidenceStore,
    FraudAssessment,
    ImageAnalysisOutput,
    PDFAnalysisOutput,
    PDFExtractedField,
)


def _base_store() -> EvidenceStore:
    return EvidenceStore(
        claim_id="CLM-ADAPTER-01",
        domain="auto",
        evidences=[
            Evidence(
                evidence_id="ev-form-incident-date",
                source_type="form",
                source_ref="claim.json#incident/date",
                claim="Date déclarée : 2026-11-17.",
                confidence=1.0,
                attributes={"incident_date": "2026-11-17"},
            )
        ],
        fraud=FraudAssessment(score=0.0, signals=[]),
        consistency=ConsistencyReport(status="consistent", issues=[]),
    )


def test_adapter_converts_valid_image_and_pdf_outputs_with_provenance():
    adapter = EvidenceAdapter()
    img = ImageAnalysisOutput(
        source_ref="left-door.jpg",
        detected_damage=True,
        damage_type="dent",
        vehicle_zone="portiere avant gauche",
        severity="moderate",
        confidence=0.91,
        bounding_boxes=[
            BoundingBox(x_min=1, y_min=2, x_max=50, y_max=60, label="dent", confidence=0.91)
        ],
        status="analyzed",
        is_synthetic_fixture=False,
        model_name="yolo-test",
        model_version="1.0",
        summary="Bosse modérée sur la portière avant gauche.",
    )
    pdf = PDFAnalysisOutput(
        source_ref="devis.pdf",
        document_type="repair_estimate",
        extracted_fields=[
            PDFExtractedField(
                field_name="reference",
                value="DEV-001",
                confidence=0.96,
                page_number=1,
                source_ref="devis.pdf#Reference",
            ),
            PDFExtractedField(
                field_name="amount_eur",
                value=1500.0,
                confidence=0.96,
                page_number=1,
                source_ref="devis.pdf#Montant",
            ),
        ],
        missing_fields=["damaged_zone", "estimate_date"],
        confidence=0.96,
        status="partial",
        parser_name="pdf-parser",
        parser_version="1.0",
    )

    store = _base_store()
    snapshot = store.model_dump()
    merged = adapter.merge_into_store(store, image_outputs=[img], pdf_outputs=[pdf])

    # Store source non muté et fraude toujours neutre
    assert store.model_dump() == snapshot
    assert merged.fraud.score == 0.0
    assert merged.fraud.signals == []

    by_id = {ev.evidence_id: ev for ev in merged.evidences}
    assert "ev-image-left-door" in by_id
    assert by_id["ev-image-left-door"].source_ref == "left-door.jpg#portiere-avant-gauche"
    assert by_id["ev-image-left-door"].attributes["model_name"] == "yolo-test"
    assert "ev-pdf-estimate-reference" in by_id
    assert "ev-pdf-estimate-amount" in by_id
    assert by_id["ev-pdf-estimate-amount"].source_ref == "devis.pdf#Montant"
    assert merged.consistency.status == "ambiguous"
    assert any("damaged_zone" in msg for msg in merged.consistency.issues)


def test_adapter_never_fabricates_evidence_on_failed_unsupported_or_scanned():
    adapter = EvidenceAdapter()
    store = _base_store()

    failed_img = ImageAnalysisOutput(
        source_ref="bad.png",
        detected_damage=None,
        confidence=0.0,
        status="unsupported",
        model_name="m",
        model_version="1",
        summary="Extension non supportée.",
        error_message="Unsupported extension",
    )
    scanned_pdf = PDFAnalysisOutput(
        source_ref="scan.pdf",
        is_scanned=True,
        confidence=0.0,
        status="scanned_ocr_required",
        parser_name="p",
        parser_version="1",
    )

    merged = adapter.merge_into_store(store, image_outputs=[failed_img], pdf_outputs=[scanned_pdf])
    assert len(merged.evidences) == len(store.evidences)
    assert merged.consistency.status == "ambiguous"
    assert len(merged.consistency.issues) == 2


def test_adapter_deduplicates_colliding_ids():
    adapter = EvidenceAdapter()
    img1 = ImageAnalysisOutput(
        source_ref="a/photo.svg",
        detected_damage=True,
        vehicle_zone="capot",
        severity="minor",
        confidence=0.85,
        status="analyzed",
        is_synthetic_fixture=True,
        model_name="svg",
        model_version="1",
        summary="Dommage 1.",
    )
    img2 = img1.model_copy(update={"source_ref": "b/photo.svg", "summary": "Dommage 2."})

    merged = adapter.merge_into_store(_base_store(), image_outputs=[img1, img2])
    ids = [ev.evidence_id for ev in merged.evidences]
    assert len(ids) == len(set(ids))
    assert "ev-image-photo" in ids
    assert "ev-image-photo-2" in ids
