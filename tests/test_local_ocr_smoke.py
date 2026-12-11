"""Test smoke opt-in pour l'OCR local Tesseract CLI + Poppler (pdftoppm).

Ignoré automatiquement lors des exécutions ``pytest`` standard hors ligne.
Pour l'exécuter explicitement lorsque Tesseract et Poppler sont installés localement :
    $env:VERICLAIM_RUN_LOCAL_OCR_SMOKE="1"; uv run pytest -v tests/test_local_ocr_smoke.py
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader

from vericlaim.adapters import EvidenceAdapter
from vericlaim.agents.pdf_analysis import (
    PDFAnalysisAgent,
    TesseractCLIOCRBackend,
    build_default_multimodal_pdf_agent,
)
from vericlaim.schemas.evidence import ConsistencyReport, Evidence, EvidenceStore, FraudAssessment

_RUN_OCR_SMOKE = os.environ.get("VERICLAIM_RUN_LOCAL_OCR_SMOKE", "").strip() == "1"


@pytest.mark.skipif(
    not (_RUN_OCR_SMOKE and TesseractCLIOCRBackend.is_available()),
    reason=(
        "Opt-in local OCR smoke test: requires VERICLAIM_RUN_LOCAL_OCR_SMOKE=1 "
        "and local tesseract + pdftoppm binaries."
    ),
)
def test_local_tesseract_ocr_bilingual_scanned_pdf_and_adapter(tmp_path):
    ocr = TesseractCLIOCRBackend(language="eng+fra")
    langs = ocr.list_languages()
    assert "eng" in langs and "fra" in langs

    # Crée un véritable PDF scanné (image uniquement, 0 caractère natif)
    canvas = Image.new("RGB", (1654, 2339), color="white")
    draw = ImageDraw.Draw(canvas)
    try:
        font = ImageFont.truetype("arial.ttf", 38)
    except OSError:
        font = ImageFont.load_default()

    y = 140
    for line in (
        "AUTO REPAIR ESTIMATE / DEVIS DE REPARATION",
        "Reference: DEV-OCR-SMOKE-01",
        "Vehicle: Peugeot 208",
        "Zone: portiere avant gauche",
        "Montant total TTC: 1850 EUR",
        "Date du devis: 2026-11-18",
    ):
        draw.text((110, y), line, fill="black", font=font)
        y += 95

    scanned_pdf = tmp_path / "scanned_estimate.pdf"
    canvas.save(scanned_pdf, "PDF", resolution=200.0)

    assert sum(len((p.extract_text() or "").strip()) for p in PdfReader(scanned_pdf).pages) == 0

    agent = build_default_multimodal_pdf_agent(language="eng+fra")
    out = agent.analyze(scanned_pdf, source_ref="scanned_estimate.pdf")
    assert out.status == "ocr_extracted"
    assert out.is_scanned is True
    assert out.ocr_applied is True
    assert len(out.page_references) == 1
    assert out.page_references[0].source_ref == "scanned_estimate.pdf#page=1"
    by_name = {f.field_name: f for f in out.extracted_fields}
    assert by_name["reference"].value == "DEV-OCR-SMOKE-01"
    assert by_name["amount_eur"].value == 1850.0
    assert by_name["estimate_date"].value == "2026-11-18"

    store = EvidenceStore(
        claim_id="CLM-OCR-SMOKE-01",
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
    merged = EvidenceAdapter().merge_into_store(store, pdf_outputs=[out])
    pdf_evs = [ev for ev in merged.evidences if ev.source_type == "pdf"]
    assert len(pdf_evs) >= 4
    assert all(ev.attributes.get("ocr_applied") is True for ev in pdf_evs)

    # Échec OCR honnête (langue inexistante) -> scanned_ocr_required, ocr_applied=False
    bad_agent = PDFAnalysisAgent(ocr_backend=TesseractCLIOCRBackend(language="nonexistent_lang_xyz"))
    failed_out = bad_agent.analyze(scanned_pdf, source_ref="scanned_estimate.pdf")
    assert failed_out.status == "scanned_ocr_required"
    assert failed_out.is_scanned is True
    assert failed_out.ocr_applied is False
    assert failed_out.extracted_fields == []
    assert len(failed_out.errors) >= 1
