"""Tests unitaires hors ligne pour PyPDFDocumentBackend et TesseractCLIOCRBackend."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from vericlaim.adapters import EvidenceAdapter
from vericlaim.agents.pdf_analysis import (
    PDFAnalysisAgent,
    PDFAnalysisConfig,
    PDFPageReference,
    PyPDFDocumentBackend,
    TesseractCLIOCRBackend,
)
from vericlaim.schemas.evidence import ConsistencyReport, Evidence, EvidenceStore, FraudAssessment

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_ESTIMATE = REPO_ROOT / "data" / "sample-claim" / "repair-estimate.txt"


def _build_digital_pdf(
    pages_lines: list[list[str]],
    *,
    encrypt_password: str | None = None,
) -> bytes:
    """Construit un véritable PDF numérique multi-pages valide lisible par pypdf."""
    writer = PdfWriter()
    for lines in pages_lines:
        page = writer.add_blank_page(width=595, height=842)
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
                NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
            }
        )
        font_ref = writer._add_object(font)
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})}
        )
        if lines:
            cmds = ["BT", "/F1 11 Tf", "50 780 Td", "16 TL"]
            for idx, line in enumerate(lines):
                escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
                if idx == 0:
                    cmds.append(f"({escaped}) Tj")
                else:
                    cmds.append(f"T* ({escaped}) Tj")
            cmds.append("ET")
            stream = DecodedStreamObject()
            stream.set_data("\n".join(cmds).encode("cp1252"))
            page[NameObject("/Contents")] = writer._add_object(stream)

    if encrypt_password is not None:
        writer.encrypt(encrypt_password)

    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


class FakeOCRSuccess:
    ocr_name = "mock-tesseract-ocr"
    ocr_version = "5.3-mock"

    def extract_text(self, pdf_path: Path) -> tuple[str, list[PDFPageReference], float]:
        text = (
            "Reference: DEV-OCR-999\n"
            "Zone: portiere avant gauche\n"
            "Montant total TTC: 1620 EUR\n"
            "Date du devis: 2026-11-20\n"
        )
        refs = [PDFPageReference(page_number=1, section="ocr", source_ref=f"{pdf_path.name}#page=1")]
        return text, refs, 0.84


class FakeOCRFailure:
    ocr_name = "failing-ocr"
    ocr_version = "0.1"

    def extract_text(self, pdf_path: Path) -> tuple[str, list[PDFPageReference], float]:
        raise RuntimeError("OCR engine crashed")


def test_native_single_page_pdf_extraction_via_pypdf(tmp_path):
    pdf_path = tmp_path / "estimate.pdf"
    pdf_path.write_bytes(
        _build_digital_pdf(
            [
                [
                    "DEVIS DE REPARATION CARROSSERIE",
                    "Reference: DEV-PYPDF-2026-01",
                    "Vehicule: Renault Clio V",
                    "Zone: portiere avant gauche",
                    "Montant total TTC: 1 850.50 EUR",
                    "Date du devis: 2026-11-18",
                    "Police: POL-AUTO-001",
                ]
            ]
        )
    )

    agent = PDFAnalysisAgent()
    out = agent.analyze(pdf_path, source_ref="estimate.pdf")

    assert out.status == "extracted"
    assert out.document_type == "repair_estimate"
    assert out.is_scanned is False
    assert out.ocr_applied is False
    assert out.missing_fields == []
    assert out.errors == []
    assert out.parser_name == "vericlaim-pypdf-document-parser"
    assert "pypdf-" in out.parser_version
    assert out.extraction_metadata["extraction_engine"] == "pypdf"
    assert out.extraction_metadata["page_count"] == 1
    assert len(out.page_references) == 1
    assert out.page_references[0].source_ref == "estimate.pdf#page=1"

    by_name = {f.field_name: f for f in out.extracted_fields}
    assert by_name["reference"].value == "DEV-PYPDF-2026-01"
    assert by_name["reference"].page_number == 1
    assert by_name["reference"].source_ref == "estimate.pdf#page=1/Reference"
    assert by_name["vehicle_model"].value == "Renault Clio V"
    assert by_name["damaged_zone"].value == "portiere avant gauche"
    assert by_name["amount_eur"].value == pytest.approx(1850.50)
    assert by_name["estimate_date"].value == "2026-11-18"
    assert by_name["policy_id"].value == "POL-AUTO-001"


def test_multipage_pdf_preserves_page_references_and_tables(tmp_path):
    pdf_path = tmp_path / "multipage-estimate.pdf"
    pdf_path.write_bytes(
        _build_digital_pdf(
            [
                [
                    "GARAGE CENTRAL",
                    "Reference: DEV-MP-404",
                    "Vehicule: Peugeot 208",
                    "Zone: aile avant droite",
                ],
                [
                    "DETAIL DES TRAVAUX",
                    "Piece | Quantite | Prix EUR",
                    "Aile avant droite | 1 | 950",
                    "Peinture metallisee | 1 | 500",
                    "Montant total TTC: 1450 EUR",
                    "Date du devis: 2026-11-21",
                ],
            ]
        )
    )

    out = PDFAnalysisAgent().analyze(pdf_path, source_ref="multipage-estimate.pdf")

    assert out.status == "extracted"
    assert out.document_type == "repair_estimate"
    assert out.missing_fields == []
    assert [p.page_number for p in out.page_references] == [1, 2]
    assert [p.source_ref for p in out.page_references] == [
        "multipage-estimate.pdf#page=1",
        "multipage-estimate.pdf#page=2",
    ]

    by_name = {f.field_name: f for f in out.extracted_fields}
    assert by_name["reference"].page_number == 1
    assert by_name["reference"].source_ref == "multipage-estimate.pdf#page=1/Reference"
    assert by_name["damaged_zone"].page_number == 1
    assert by_name["amount_eur"].page_number == 2
    assert by_name["amount_eur"].value == 1450.0
    assert by_name["amount_eur"].source_ref == "multipage-estimate.pdf#page=2/Montant total TTC"
    assert by_name["estimate_date"].page_number == 2
    assert by_name["estimate_date"].value == "2026-11-21"

    assert len(out.tables) == 1
    assert out.tables[0].page_number == 2
    assert out.tables[0].headers == ["Piece", "Quantite", "Prix EUR"]
    assert len(out.tables[0].rows) == 2


def test_missing_fields_produces_partial_status(tmp_path):
    pdf_path = tmp_path / "partial.pdf"
    pdf_path.write_bytes(
        _build_digital_pdf(
            [
                [
                    "Reference: DEV-PARTIAL-77",
                    "Zone: capot avant",
                    "Commentaire: devis provisoire en attente de chiffrage",
                ]
            ]
        )
    )

    out = PDFAnalysisAgent().analyze(pdf_path, source_ref="partial.pdf")
    assert out.status == "partial"
    assert out.document_type == "repair_estimate"
    assert "amount_eur" in out.missing_fields
    assert "estimate_date" in out.missing_fields
    assert len(out.extracted_fields) == 2
    assert len(out.warnings) >= 1


def test_scanned_pdf_without_and_with_ocr_and_ocr_failure(tmp_path):
    # Véritable PDF valide de 2 pages sans aucun texte natif (simule un scan image)
    scanned_path = tmp_path / "scanned.pdf"
    scanned_path.write_bytes(_build_digital_pdf([[], []]))

    # 1. Sans OCR -> scanned_ocr_required, ocr_applied=False
    no_ocr = PDFAnalysisAgent().analyze(scanned_path, source_ref="scanned.pdf")
    assert no_ocr.status == "scanned_ocr_required"
    assert no_ocr.is_scanned is True
    assert no_ocr.ocr_applied is False
    assert no_ocr.extracted_fields == []
    assert [p.page_number for p in no_ocr.page_references] == [1, 2]
    assert no_ocr.extraction_metadata["native_alnum_chars"] == 0

    # 2. Avec OCR injecté -> ocr_extracted, ocr_applied=True
    with_ocr = PDFAnalysisAgent(ocr_backend=FakeOCRSuccess()).analyze(
        scanned_path, source_ref="scanned.pdf"
    )
    assert with_ocr.status == "ocr_extracted"
    assert with_ocr.is_scanned is True
    assert with_ocr.ocr_applied is True
    assert with_ocr.confidence == pytest.approx(0.84)
    assert "mock-tesseract-ocr" in with_ocr.parser_name
    by_name = {f.field_name: f for f in with_ocr.extracted_fields}
    assert by_name["reference"].value == "DEV-OCR-999"
    assert by_name["amount_eur"].value == 1620.0

    # 3. OCR désactivé par configuration -> jamais exécuté
    disabled_ocr = PDFAnalysisAgent(
        ocr_backend=FakeOCRSuccess(),
        config=PDFAnalysisConfig(enable_ocr_fallback=False),
    ).analyze(scanned_path, source_ref="scanned.pdf")
    assert disabled_ocr.status == "scanned_ocr_required"
    assert disabled_ocr.ocr_applied is False

    # 4. OCR qui échoue -> ne prétend jamais ocr_applied=True
    failed_ocr = PDFAnalysisAgent(ocr_backend=FakeOCRFailure()).analyze(
        scanned_path, source_ref="scanned.pdf"
    )
    assert failed_ocr.status == "scanned_ocr_required"
    assert failed_ocr.is_scanned is True
    assert failed_ocr.ocr_applied is False
    assert failed_ocr.extracted_fields == []
    assert any("OCR engine crashed" in e for e in failed_ocr.errors)


def test_corrupt_empty_encrypted_and_unsupported_documents(tmp_path):
    agent = PDFAnalysisAgent()

    # 1. Vide (0 octets)
    empty_file = tmp_path / "empty.pdf"
    empty_file.write_bytes(b"")
    empty_out = agent.analyze(empty_file, source_ref="empty.pdf")
    assert empty_out.status == "empty"
    assert empty_out.extracted_fields == []

    # 2. PDF valide avec 0 page
    zero_page_buf = io.BytesIO()
    PdfWriter().write(zero_page_buf)
    zero_page = tmp_path / "zero-pages.pdf"
    zero_page.write_bytes(zero_page_buf.getvalue())
    zero_out = agent.analyze(zero_page, source_ref="zero-pages.pdf")
    assert zero_out.status == "empty"
    assert zero_out.extracted_fields == []

    # 3. Corrompu (octets invalides et PDF tronqué)
    garbage = tmp_path / "garbage.pdf"
    garbage.write_bytes(b"NOT_A_PDF")
    assert agent.analyze(garbage).status == "failed"

    truncated = tmp_path / "truncated.pdf"
    truncated.write_bytes(b"%PDF-1.7\n1 0 obj\n<< /Broken /Stream")
    trunc_out = agent.analyze(truncated, source_ref="truncated.pdf")
    assert trunc_out.status == "failed"
    assert trunc_out.extracted_fields == []

    # 4. PDF chiffré par mot de passe
    encrypted = tmp_path / "encrypted.pdf"
    encrypted.write_bytes(
        _build_digital_pdf([["Reference: DEV-SECRET-1"]], encrypt_password="top-secret-password")
    )
    enc_out = agent.analyze(encrypted, source_ref="encrypted.pdf")
    assert enc_out.status == "failed"
    assert enc_out.extracted_fields == []
    assert enc_out.extraction_metadata.get("is_encrypted") is True
    assert any("chiffré" in err.lower() for err in enc_out.errors)

    # 5. Extension non supportée
    unsupported = tmp_path / "report.docx"
    unsupported.write_bytes(b"PK\x03\x04dummy-docx")
    unsup_out = agent.analyze(unsupported, source_ref="report.docx")
    assert unsup_out.status == "unsupported"
    assert unsup_out.extracted_fields == []


def test_sample_txt_regression_and_evidence_adapter_compatibility(tmp_path):
    agent = PDFAnalysisAgent()
    txt_out = agent.analyze(SAMPLE_ESTIMATE, source_ref="repair-estimate.txt")
    assert txt_out.status == "extracted"
    assert txt_out.document_type == "repair_estimate"

    pdf_path = tmp_path / "adapter-estimate.pdf"
    pdf_path.write_bytes(
        _build_digital_pdf(
            [
                [
                    "Reference: DEV-ADAPT-10",
                    "Zone: portiere avant gauche",
                    "Montant total TTC: 1850 EUR",
                    "Date du devis: 2026-11-18",
                ]
            ]
        )
    )
    pdf_out = agent.analyze(pdf_path, source_ref="adapter-estimate.pdf")
    store = EvidenceStore(
        claim_id="CLM-PDF-ADAPT-01",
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

    merged = EvidenceAdapter().merge_into_store(store, pdf_outputs=[pdf_out])
    by_id = {ev.evidence_id: ev for ev in merged.evidences}
    assert "ev-pdf-estimate-reference" in by_id
    assert "ev-pdf-estimate-zone" in by_id
    assert "ev-pdf-estimate-amount" in by_id
    assert "ev-pdf-estimate-date" in by_id
    assert by_id["ev-pdf-estimate-amount"].attributes["page_number"] == 1
    assert by_id["ev-pdf-estimate-amount"].attributes["parser_name"] == PyPDFDocumentBackend.parser_name
    assert merged.consistency.status == "consistent"


def test_tesseract_cli_adapter_reports_honest_availability(tmp_path):
    # Sans binaire configuré, extract_text échoue proprement (sans jamais fabriquer de texte)
    adapter = TesseractCLIOCRBackend(tesseract_cmd="", pdftoppm_cmd="")
    assert adapter.language == "eng+fra"
    assert adapter.tesseract_cmd is None
    assert adapter.pdftoppm_cmd is None
    dummy = tmp_path / "scan.pdf"
    dummy.write_bytes(b"%PDF-1.4\n%%EOF\n")
    with pytest.raises(RuntimeError):
        adapter.extract_text(dummy)


def test_native_digital_pdf_does_not_invoke_ocr_backend(tmp_path):
    pdf_path = tmp_path / "native.pdf"
    pdf_path.write_bytes(
        _build_digital_pdf(
            [
                [
                    "Reference: DEV-NO-OCR-1",
                    "Zone: capot avant",
                    "Montant total TTC: 950 EUR",
                    "Date du devis: 2026-11-20",
                ]
            ]
        )
    )
    ocr_calls = 0

    class CountingOCR:
        ocr_name = "counting-ocr"
        ocr_version = "1.0"

        def extract_text(self, _pdf_path: Path) -> tuple[str, list[PDFPageReference], float]:
            nonlocal ocr_calls
            ocr_calls += 1
            raise AssertionError("OCR must not be invoked on a native digital PDF")

    out = PDFAnalysisAgent(ocr_backend=CountingOCR()).analyze(pdf_path, source_ref="native.pdf")
    assert ocr_calls == 0
    assert out.status == "extracted"
    assert out.is_scanned is False
    assert out.ocr_applied is False
    assert out.extraction_metadata["extraction_engine"] == "pypdf"


def test_pypdf_modules_have_no_coupling_to_reasoning_or_decisions():
    import vericlaim.agents.pdf_analysis.ocr_backend as ocr_mod
    import vericlaim.agents.pdf_analysis.pypdf_backend as pypdf_mod

    for mod_file in (Path(pypdf_mod.__file__), Path(ocr_mod.__file__)):
        text = mod_file.read_text(encoding="utf-8")
        assert "agents.generator" not in text
        assert "agents.reflection" not in text
        assert "orchestration" not in text
        assert "covered" not in text
