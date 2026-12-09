"""Tests unitaires des agents documentaire et vision (extraction OCR/CV)."""
from __future__ import annotations

from pathlib import Path

import pytest

from app.pipeline.agents.document_agent import extract_estimate_fields
from app.pipeline.agents.image_agent import analyze_image_document
from app.pipeline.context import DocumentInfo

REPO = Path(__file__).resolve().parents[2]
SAMPLE = REPO / "data" / "sample-claim"
EVAL = REPO / "data" / "evaluation"


def _doc(path: Path, doc_type: str, doc_id: str = "attachment-01") -> DocumentInfo:
    return DocumentInfo(
        doc_id=doc_id, filename=path.name, path=path, doc_type=doc_type,
        size_bytes=path.stat().st_size, status="ok",
    )


class TestExtractionDevis:
    def test_montant_date_reference(self):
        text = ("DOCUMENT SYNTHETIQUE - DEVIS\n"
                "Reference: DEV-001\n"
                "Montant total TTC: 1850 EUR\n"
                "Date du devis: 2026-11-18")
        fields = extract_estimate_fields(text)
        assert fields["amount_eur"] == 1850
        assert fields["estimate_date"] == "2026-11-18"
        assert fields["reference"] == "DEV-001"

    def test_variantes_montant(self):
        assert extract_estimate_fields("Total: 2 350,50 EUR")["amount_eur"] == pytest.approx(2350.5)
        assert extract_estimate_fields("montant total : 9800 euros")["amount_eur"] == 9800
        assert extract_estimate_fields("Total : 750 €")["amount_eur"] == 750

    def test_zones_endommagees(self):
        fields = extract_estimate_fields(
            "Zone: aile avant gauche et portiere avant gauche\nMontant: 1000 EUR")
        assert any("aile" in z or "portière" in z for z in fields["damaged_zones"])

    def test_texte_sans_devis(self):
        fields = extract_estimate_fields("Bonjour, ce document n'est pas un devis.")
        assert "amount_eur" not in fields


class TestVision:
    def test_svg_marqueur_dommage_detecte(self):
        finding = analyze_image_document(_doc(SAMPLE / "damage-left-side.svg", "image"))
        assert finding["damage_detected"] is True
        assert finding["analysis_path"] == "synthetic-marker"
        assert finding["severity"] in ("light", "moderate", "severe")
        assert finding["bbox"] is not None

    def test_svg_sans_dommage_conclusion_fiable(self):
        finding = analyze_image_document(_doc(SAMPLE / "damage-rear-view.svg", "image"))
        assert finding["damage_detected"] is False
        assert finding["analysis_path"] == "synthetic-marker"
        assert finding["severity"] == "none"
        assert finding["confidence"] >= 0.8

    def test_svg_pare_choc_avant_clair(self):
        finding = analyze_image_document(_doc(SAMPLE / "damage-front-bumper.svg", "image"))
        assert finding["damage_detected"] is False

    def test_pdf_corrompu_marque_unreadable(self):
        """Un PDF corrompu est piégé en low_quality (traité par l'agent)."""
        from app.pipeline.agents.document_agent import read_document
        from app.pipeline.errors import PipelineError

        doc = _doc(EVAL / "attachments" / "corrupt-estimate.pdf", "pdf")
        with pytest.raises(PipelineError) as excinfo:
            read_document(doc, "fra")
        assert excinfo.value.state.value == "low_quality"

    def test_devis_texte_extrait_depuis_sample(self):
        doc = _doc(SAMPLE / "repair-estimate.txt", "txt")
        from app.pipeline.agents.document_agent import read_document

        result = read_document(doc, "fra")
        fields = extract_estimate_fields(result["text"])
        assert fields["amount_eur"] == 1850

    def test_svg_repli_mupdf_sans_rlpycairo(self, monkeypatch):
        """Sans rlPyCairo (déploiement cloud), le repli PyMuPDF rend le SVG.

        drawToString lève ImportError (rlPyCairo absent) → render_svg bascule
        sur PyMuPDF ; l'image produite reste analysable par OpenCV.
        """
        import reportlab.graphics.renderPM as renderPM

        def _boom(*args, **kwargs):
            raise ImportError("rlPyCairo absent (simulation déploiement cloud)")

        monkeypatch.setattr(renderPM, "drawToString", _boom)
        from app.pipeline.agents.image_agent import render_svg

        img = render_svg(str(SAMPLE / "damage-front-bumper.svg"))
        assert img is not None
        assert img.shape[0] > 100 and img.shape[1] > 100
