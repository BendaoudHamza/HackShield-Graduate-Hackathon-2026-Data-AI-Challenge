"""Tests for the FR/EN/AR document extraction agent and multi-doc orchestration."""

from __future__ import annotations

import tempfile
from pathlib import Path
from types import SimpleNamespace

import cv2
import httpx
import numpy as np
import pymupdf
import pytest

from backend.agents.document_agent import (
    _ocr_predict_on_path,
    analyze_document,
)
from backend.orchestrator import process_claim
from backend.reasoning.llm_client import OllamaClient
from backend.schemas import EvidenceItem, validate_against_contract

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.asyncio
async def test_extracts_starter_repair_estimate_regardless_of_claim_id() -> None:
    items, err = await analyze_document(
        "CLM-ARBITRARY-999",
        "data/sample-claim/repair-estimate.txt",
    )
    assert err is None
    assert len(items) == 1
    item = items[0]
    assert isinstance(item, EvidenceItem)
    assert item.evidence_id == "ev-pdf-estimate-amount"
    assert item.source_type == "pdf"
    assert item.source_ref == "repair-estimate.txt"
    assert item.confidence == 0.98
    assert item.attributes["reference"] == "DEV-001"
    assert item.attributes["amount_eur"] == 1850.0
    assert item.attributes["estimated_amount"] == 1850.0
    assert item.attributes["currency"] == "EUR"
    assert item.attributes["estimate_date"] == "2026-11-18"
    assert item.attributes["zone"] == "aile avant gauche et portiere avant gauche"
    assert item.attributes["canonical_zones"] == ["front", "left_side"]
    assert item.attributes["script"] == "fr"


@pytest.mark.asyncio
async def test_missing_traversal_and_nonexistent_doc_paths() -> None:
    assert await analyze_document("CLM-ANY", None) == ([], None)
    assert await analyze_document("CLM-ANY", "   ") == ([], None)
    assert await analyze_document("CLM-ANY", "../../.env") == ([], "invalid_input")
    assert await analyze_document("CLM-ANY", "/etc/passwd") == ([], "invalid_input")
    assert await analyze_document("CLM-ANY", "does-not-exist.pdf") == (
        [],
        "extraction_failed",
    )


@pytest.mark.asyncio
async def test_multilingual_numbers_dates_zones_and_empty_docs(
    tmp_path: Path,
) -> None:
    eu_doc = tmp_path / "eu_estimate.txt"
    eu_doc.write_text(
        "Devis DEV-202\n"
        "Zone endommagee: aile avant gauche et pare-chocs avant\n"
        "Montant total TTC: 1 850,50 EUR\n"
        "Date du devis: 18/11/2026\n",
        encoding="utf-8",
    )
    eu_items, eu_err = await analyze_document("CLM-EU", str(eu_doc))
    assert eu_err is None
    assert eu_items[0].attributes["amount_eur"] == 1850.5
    assert eu_items[0].attributes["estimate_date"] == "2026-11-18"
    assert eu_items[0].attributes["zone"] == "aile avant gauche et pare-chocs avant"
    assert eu_items[0].attributes["canonical_zones"] == ["front", "left_side"]
    assert eu_items[0].attributes["reference"] == "DEV-202"

    en_doc = tmp_path / "en_estimate.txt"
    en_doc.write_text(
        "REPAIR ESTIMATE\n"
        "Reference: DEV-303\n"
        "Damage zone: Front-left fender\n"
        "Total: 1,850.50 EUR\n"
        "Date: 2026-11-18\n",
        encoding="utf-8",
    )
    en_items, en_err = await analyze_document("CLM-EN", str(en_doc))
    assert en_err is None
    assert en_items[0].attributes["amount_eur"] == 1850.5
    assert en_items[0].attributes["script"] == "en"
    assert en_items[0].attributes["zone"] == "Front-left fender"

    ar_doc = tmp_path / "ar_estimate.txt"
    ar_doc.write_text(
        "تقرير إصلاح المركبة\n"
        "المرجع: DEV-404\n"
        "المنطقة: المصد الأمامي\n"
        "المبلغ الإجمالي: 2400 MAD\n"
        "تاريخ العرض: 18/11/2026\n",
        encoding="utf-8",
    )
    ar_items, ar_err = await analyze_document("CLM-AR", str(ar_doc))
    assert ar_err is None
    assert ar_items[0].attributes["estimated_amount"] == 2400.0
    assert ar_items[0].attributes["currency"] == "MAD"
    assert ar_items[0].attributes.get("amount_eur") is None
    assert ar_items[0].attributes["estimate_date"] == "2026-11-18"
    assert ar_items[0].attributes["script"] == "ar"
    assert ar_items[0].attributes["canonical_zones"] == ["front"]

    junk_doc = tmp_path / "junk.txt"
    junk_doc.write_text("nothing useful here", encoding="utf-8")
    assert await analyze_document("CLM-JUNK", str(junk_doc)) == (
        [],
        "extraction_failed",
    )


@pytest.mark.asyncio
async def test_native_pdf_and_scanned_pdf_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    native_pdf = tmp_path / "native_estimate.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text(
        (72, 72),
        "DEVIS DE REPARATION AUTO\n"
        "Reference: DEV-505\n"
        "Zone: aile avant gauche\n"
        "Montant total TTC: 1.850,75 EUR\n"
        "Date du devis: 18/11/2026\n",
    )
    doc.save(str(native_pdf))
    doc.close()

    items, err = await analyze_document("CLM-PDF-NATIVE", str(native_pdf), doc_index=2)
    assert err is None
    assert len(items) == 1
    assert items[0].evidence_id == "ev-pdf-02-estimate-amount"
    assert items[0].confidence == 0.95
    assert items[0].attributes["extraction_method"] == "native_pdf"
    assert items[0].attributes["amount_eur"] == 1850.75
    assert items[0].attributes["estimate_date"] == "2026-11-18"

    # Scanned PDF containing a heavily blurred image fails blur gate -> low_quality
    blur_img = tmp_path / "blur.png"
    smooth = cv2.GaussianBlur(np.full((240, 240, 3), 128, dtype=np.uint8), (21, 21), 0)
    cv2.imwrite(str(blur_img), smooth)

    blur_pdf = tmp_path / "scanned_blur.pdf"
    bdoc = pymupdf.open()
    bpage = bdoc.new_page(width=240, height=240)
    bpage.insert_image(bpage.rect, filename=str(blur_img))
    bdoc.save(str(blur_pdf))
    bdoc.close()

    assert await analyze_document("CLM-PDF-BLUR", str(blur_pdf)) == ([], "low_quality")

    # Crisp scanned PDF without PADDLEOCR_MODELS_DIR configured returns clean extraction_failed
    monkeypatch.delenv("PADDLEOCR_MODELS_DIR", raising=False)
    crisp = np.full((300, 300, 3), 240, dtype=np.uint8)
    for x in range(15, 300, 30):
        cv2.line(crisp, (x, 0), (x, 299), (10, 10, 10), 2)
        cv2.line(crisp, (0, x), (299, x), (10, 10, 10), 2)
    crisp_img = tmp_path / "crisp.png"
    cv2.imwrite(str(crisp_img), crisp)

    crisp_pdf = tmp_path / "scanned_crisp.pdf"
    cdoc = pymupdf.open()
    cpage = cdoc.new_page(width=300, height=300)
    cpage.insert_image(cpage.rect, filename=str(crisp_img))
    cdoc.save(str(crisp_pdf))
    cdoc.close()

    assert await analyze_document("CLM-PDF-NO-OCR", str(crisp_pdf)) == (
        [],
        "extraction_failed",
    )


def test_ocr_predict_on_path_supports_paddleocr_3x_payload() -> None:
    class _FakePaddleEngine:
        def predict(self, *, input: str):
            return [
                SimpleNamespace(
                    json={
                        "res": {
                            "rec_texts": ["Montant total TTC: 1850 EUR", "Date: 18/11/2026"],
                            "rec_scores": [0.96, 0.94],
                        }
                    }
                )
            ]

    parsed = _ocr_predict_on_path(_FakePaddleEngine(), "ignored.png")
    assert parsed == [
        ("Montant total TTC: 1850 EUR", 0.96),
        ("Date: 18/11/2026", 0.94),
    ]


@pytest.mark.asyncio
async def test_orchestrator_processes_multiple_documents_concurrently(
    tmp_path: Path,
) -> None:
    d1 = tmp_path / "quote1.txt"
    d2 = tmp_path / "quote2.txt"
    d1.write_text(
        "Devis DEV-001\nZone: portiere avant gauche\nMontant total TTC: 1850 EUR\nDate du devis: 2026-11-18\n",
        encoding="utf-8",
    )
    d2.write_text(
        "Facture complementaire DEV-002\nZone: aile avant gauche\nMontant total TTC: 1850 EUR\nDate du devis: 2026-11-18\n",
        encoding="utf-8",
    )
    svg = tmp_path / "damage-left-side.svg"
    svg.write_text(
        (REPO_ROOT / "data" / "sample-claim" / "damage-left-side.svg").read_text(
            encoding="utf-8"
        ),
        encoding="utf-8",
    )

    claim = {
        "claim_id": "CLM-MULTI-DOC",
        "policy_id": "POL-SYN-AUTO-001",
        "incident": {
            "date": "2026-11-17",
            "type": "collision",
            "description": "Lateral impact while parking.",
        },
        "estimated_amount_eur": 1850,
        "attachments": [svg.name, d1.name, d2.name],
    }

    def _fail(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Offline", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(_fail)) as http:
        llm = OllamaClient(base_url="http://127.0.0.1:59999", client=http)
        store, result = await process_claim(
            claim, base_dir=tmp_path, llm_client=llm, embed_client=http
        )

    assert store is not None
    validate_against_contract(store)
    pdf_items = [e for e in store.evidences if e.source_type == "pdf"]
    assert len(pdf_items) == 2
    assert {e.evidence_id for e in pdf_items} == {
        "ev-pdf-estimate-amount",
        "ev-pdf-02-estimate-amount",
    }
    assert result.decision == "covered"


@pytest.mark.asyncio
async def test_document_agent_allows_custom_uploads_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    uploads_dir = tmp_path / "custom_uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True)
    doc_file = uploads_dir / "custom_estimate.txt"
    doc_file.write_text(
        "Reference: DEV-888\nMontant total TTC: 1850 EUR\nDate du devis: 2026-11-18\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path / "other_tmp"))
    monkeypatch.setenv("VERICLAIM_UPLOADS_DIR", str(uploads_dir))
    items, err = await analyze_document("CLM-CUSTOM-UP", str(doc_file))
    assert err is None
    assert len(items) == 1
    assert items[0].attributes["amount_eur"] == 1850.0


@pytest.mark.asyncio
async def test_document_agent_parses_spaced_french_letter(
    tmp_path: Path,
) -> None:
    spaced_pdf = tmp_path / "spaced_fr_letter.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text(
        (72, 72),
        "1 5 m a r s 2 0 2 6\n"
        "SUIVI DE VOTRE SINISTRE AUTO\n"
        "R é f é r e n c e s i n i s t r e\n"
        "9 9 9 0 0 0 1 1 1 2 2\n"
        "C o n t r a t\n"
        "8 8 8 0 0 0 3 3 3 4 4\n",
    )
    doc.save(str(spaced_pdf))
    doc.close()

    items, err = await analyze_document("99900011122", str(spaced_pdf))
    assert err is None
    assert len(items) == 1
    assert items[0].attributes["reference"] == "99900011122"
    assert items[0].attributes["estimate_date"] == "2026-03-15"
    assert items[0].attributes.get("amount_eur") is None
