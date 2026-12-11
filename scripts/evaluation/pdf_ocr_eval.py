"""Controlled synthetic evaluation for digital PDF extraction (pypdf) and scanned OCR (Tesseract).

Strictly separates:
- Digital text extraction via ``PyPDFDocumentBackend`` (``pypdf`` + UTF-8 ``.txt``).
- Scanned image-only PDF extraction via ``TesseractCLIOCRBackend`` (``tesseract`` + ``pdftoppm``).

All synthetic test PDFs are generated inside a temporary directory and cleaned up
automatically. Real-world scanned-document OCR CER/WER is explicitly marked ``not_evaluated``.
"""

from __future__ import annotations

import io
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from vericlaim.agents.pdf_analysis import (
    PDFAnalysisAgent,
    TesseractCLIOCRBackend,
    build_default_multimodal_pdf_agent,
)

from .metrics import compute_cer, compute_wer, summarize_latencies_ms

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_TXT_PATH = REPO_ROOT / "data" / "sample-claim" / "repair-estimate.txt"


def _build_digital_pdf_bytes(
    pages_lines: list[list[str]],
    *,
    encrypt_password: str | None = None,
) -> bytes:
    """Create a valid native multi-page digital PDF readable by pypdf."""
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


def _render_scanned_pdf(pages_lines: list[list[str]], dest_path: Path) -> None:
    """Render image-only scanned-style PDF pages with Pillow (0 native pypdf chars)."""
    try:
        font = ImageFont.truetype("arial.ttf", 38)
    except OSError:
        font = ImageFont.load_default()

    images: list[Image.Image] = []
    for lines in pages_lines:
        canvas = Image.new("RGB", (1654, 2339), color="white")
        draw = ImageDraw.Draw(canvas)
        y = 140
        for line in lines:
            draw.text((110, y), line, fill="black", font=font)
            y += 95
        images.append(canvas)

    first, *rest = images
    first.save(dest_path, "PDF", resolution=200.0, save_all=bool(rest), append_images=rest)


@dataclass(frozen=True)
class _FieldCase:
    case_id: str
    filename: str
    pages_lines: list[list[str]]
    expected_status: str
    expected_doc_type: str
    expected_fields: dict[str, Any]
    expected_missing_fields: list[str]
    expected_page_count: int
    expected_min_tables: int = 0
    existing_path: Path | None = None


def _compare_field_value(expected: Any, actual: Any) -> bool:
    if isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
        return abs(float(expected) - float(actual)) < 1e-6
    if isinstance(expected, str) and isinstance(actual, str):
        return expected.strip().lower() == actual.strip().lower()
    return expected == actual


def _evaluate_field_extraction(
    agent: PDFAnalysisAgent,
    doc_path: Path,
    case: _FieldCase,
    *,
    repeats: int,
) -> tuple[dict[str, Any], list[float]]:
    latencies: list[float] = []
    out = None
    for _ in range(repeats):
        t0 = time.perf_counter()
        out = agent.analyze(doc_path, source_ref=case.filename)
        latencies.append((time.perf_counter() - t0) * 1000.0)

    assert out is not None
    extracted_map = {f.field_name: f.value for f in out.extracted_fields}
    field_checks: dict[str, dict[str, Any]] = {}
    matched = 0
    for field_name, exp_val in case.expected_fields.items():
        actual_val = extracted_map.get(field_name)
        ok = field_name in extracted_map and _compare_field_value(exp_val, actual_val)
        if ok:
            matched += 1
        field_checks[field_name] = {
            "expected": exp_val,
            "actual": actual_val,
            "exact_match": ok,
        }

    expected_page_refs = [f"{case.filename}#page={i}" for i in range(1, case.expected_page_count + 1)]
    actual_page_refs = [ref.source_ref for ref in out.page_references]
    page_refs_ok = actual_page_refs == expected_page_refs
    missing_fields_ok = sorted(out.missing_fields) == sorted(case.expected_missing_fields)
    doc_type_ok = out.document_type == case.expected_doc_type
    status_ok = out.status == case.expected_status
    tables_ok = len(out.tables) >= case.expected_min_tables

    return (
        {
            "case_id": case.case_id,
        "filename": case.filename,
        "status": out.status,
        "status_ok": status_ok,
        "is_scanned": out.is_scanned,
        "ocr_applied": out.ocr_applied,
        "document_type": out.document_type,
        "document_type_ok": doc_type_ok,
        "fields_matched": matched,
        "fields_total": len(case.expected_fields),
        "field_checks": field_checks,
        "expected_missing_fields": case.expected_missing_fields,
        "actual_missing_fields": out.missing_fields,
        "missing_fields_ok": missing_fields_ok,
        "page_references": actual_page_refs,
        "page_references_ok": page_refs_ok,
        "tables_extracted": len(out.tables),
        "tables_ok": tables_ok,
        "errors": out.errors,
        "warnings": out.warnings,
        "parser_name": out.parser_name,
        "parser_version": out.parser_version,
        "latency_ms": summarize_latencies_ms(latencies),
        },
        latencies,
    )


def evaluate_digital_pdf_extraction(*, repeats: int = 5) -> dict[str, Any]:
    """Evaluate native digital PDF (pypdf) and .txt extraction on controlled synthetic docs."""
    agent = PDFAnalysisAgent(ocr_backend=None)
    cases_summary: list[dict[str, Any]] = []
    negative_cases: list[dict[str, Any]] = []
    all_latencies: list[float] = []

    positive_cases = [
        _FieldCase(
            case_id="organizer_sample_txt",
            filename="repair-estimate.txt",
            pages_lines=[],
            expected_status="extracted",
            expected_doc_type="repair_estimate",
            expected_fields={
                "reference": "DEV-001",
                "vehicle_model": "modele fictif VC-01",
                "damaged_zone": "aile avant gauche et portiere avant gauche",
                "amount_eur": 1850.0,
                "estimate_date": "2026-11-18",
            },
            expected_missing_fields=[],
            expected_page_count=1,
            existing_path=SAMPLE_TXT_PATH,
        ),
        _FieldCase(
            case_id="digital_single_page_fr",
            filename="digital_single_page_fr.pdf",
            pages_lines=[
                [
                    "DEVIS DE REPARATION CARROSSERIE",
                    "Reference: DEV-DIG-2026-01",
                    "Vehicule: Renault Clio V",
                    "Zone: portiere avant gauche",
                    "Montant total TTC: 1 850.50 EUR",
                    "Date du devis: 2026-11-18",
                    "Police: POL-SYN-AUTO-001",
                ]
            ],
            expected_status="extracted",
            expected_doc_type="repair_estimate",
            expected_fields={
                "reference": "DEV-DIG-2026-01",
                "vehicle_model": "Renault Clio V",
                "damaged_zone": "portiere avant gauche",
                "amount_eur": 1850.50,
                "estimate_date": "2026-11-18",
                "policy_id": "POL-SYN-AUTO-001",
            },
            expected_missing_fields=[],
            expected_page_count=1,
        ),
        _FieldCase(
            case_id="digital_multipage_bilingual_table",
            filename="digital_multipage_bilingual_table.pdf",
            pages_lines=[
                [
                    "AUTO REPAIR ESTIMATE / DEVIS DE REPARATION",
                    "Reference: DEV-DIG-MP-02",
                    "Vehicle: Peugeot 208",
                    "Zone: pare-chocs avant",
                    "Poste | Quantite | Montant EUR",
                    "Pare-chocs avant | 1 | 920.00",
                    "Peinture et main d oeuvre | 1 | 480.00",
                ],
                [
                    "SUMMARY / SYNTHESE",
                    "Total Amount TTC: 1400.00 EUR",
                    "Estimate Date: 2026-11-22",
                    "Policy ID: POL-SYN-AUTO-002",
                ],
            ],
            expected_status="extracted",
            expected_doc_type="repair_estimate",
            expected_fields={
                "reference": "DEV-DIG-MP-02",
                "vehicle_model": "Peugeot 208",
                "damaged_zone": "pare-chocs avant",
                "amount_eur": 1400.0,
                "estimate_date": "2026-11-22",
                "policy_id": "POL-SYN-AUTO-002",
            },
            expected_missing_fields=[],
            expected_page_count=2,
            expected_min_tables=1,
        ),
        _FieldCase(
            case_id="digital_partial_missing_fields",
            filename="digital_partial_missing_fields.pdf",
            pages_lines=[
                [
                    "DEVIS DE REPARATION PARTIEL",
                    "Reference: DEV-PART-03",
                    "Zone: aile arriere droite",
                ]
            ],
            expected_status="partial",
            expected_doc_type="repair_estimate",
            expected_fields={
                "reference": "DEV-PART-03",
                "damaged_zone": "aile arriere droite",
            },
            expected_missing_fields=["amount_eur", "estimate_date"],
            expected_page_count=1,
        ),
    ]

    with tempfile.TemporaryDirectory(prefix="vericlaim_eval_pdf_") as tmp_dir:
        tmp = Path(tmp_dir)
        for case in positive_cases:
            doc_path = case.existing_path
            if doc_path is None:
                doc_path = tmp / case.filename
                doc_path.write_bytes(_build_digital_pdf_bytes(case.pages_lines))
            res, raw_lats = _evaluate_field_extraction(agent, doc_path, case, repeats=repeats)
            cases_summary.append(res)
            all_latencies.extend(raw_lats)

        # Negative / error-handling cases
        neg_specs: list[tuple[str, str, bytes, str]] = [
            ("corrupt_pdf", "corrupt.pdf", b"NOT_A_PDF_BINARY_GARBAGE", "failed"),
            ("empty_pdf_bytes", "empty.pdf", b"", "empty"),
            (
                "encrypted_pdf",
                "encrypted.pdf",
                _build_digital_pdf_bytes([["Reference: DEV-SECRET"]], encrypt_password="secret"),
                "failed",
            ),
            ("unsupported_docx", "notes.docx", b"PK\x03\x04fake-docx", "unsupported"),
        ]
        # Also test valid 0-page PDF
        zero_page_writer = PdfWriter()
        zero_buf = io.BytesIO()
        zero_page_writer.write(zero_buf)
        neg_specs.append(("zero_page_pdf", "zero_pages.pdf", zero_buf.getvalue(), "empty"))

        for neg_id, fname, payload, expected_status in neg_specs:
            p = tmp / fname
            p.write_bytes(payload)
            t0 = time.perf_counter()
            out = agent.analyze(p, source_ref=fname)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            negative_cases.append(
                {
                    "case_id": neg_id,
                    "filename": fname,
                    "expected_status": expected_status,
                    "actual_status": out.status,
                    "handled_honestly": out.status == expected_status and not out.ocr_applied,
                    "errors": out.errors,
                    "latency_ms": round(elapsed_ms, 3),
                }
            )

    # Aggregate field exact match
    fields_matched_total = sum(c["fields_matched"] for c in cases_summary)
    fields_evaluated_total = sum(c["fields_total"] for c in cases_summary)
    per_field_totals: dict[str, dict[str, int]] = {}
    for c in cases_summary:
        for fname, info in c["field_checks"].items():
            bucket = per_field_totals.setdefault(fname, {"matched": 0, "total": 0})
            bucket["total"] += 1
            if info["exact_match"]:
                bucket["matched"] += 1

    return {
        "evaluation_type": "controlled_synthetic_digital_extraction",
        "engine": "pypdf (plus UTF-8 .txt for organizer sample fixture)",
        "repeats_per_document": repeats,
        "positive_documents_evaluated": len(cases_summary),
        "negative_documents_evaluated": len(negative_cases),
        "aggregate_field_extraction": {
            "matched": fields_matched_total,
            "total": fields_evaluated_total,
            "exact_match_rate": (
                round(fields_matched_total / fields_evaluated_total, 6)
                if fields_evaluated_total
                else None
            ),
            "per_field": {
                k: {
                    "matched": v["matched"],
                    "total": v["total"],
                    "exact_match_rate": round(v["matched"] / v["total"], 6),
                }
                for k, v in per_field_totals.items()
            },
            "vehicle_registration": {
                "status": "not_applicable",
                "reason": (
                    "PyPDFDocumentBackend intentionally does not extract vehicle_registration "
                    "to comply with synthetic dataset privacy rules."
                ),
            },
        },
        "document_type_accuracy": {
            "matched": sum(1 for c in cases_summary if c["document_type_ok"]),
            "total": len(cases_summary),
        },
        "page_reference_accuracy": {
            "matched": sum(1 for c in cases_summary if c["page_references_ok"]),
            "total": len(cases_summary),
        },
        "missing_field_detection_accuracy": {
            "matched": sum(1 for c in cases_summary if c["missing_fields_ok"]),
            "total": len(cases_summary),
        },
        "table_extraction_cases_passed": {
            "matched": sum(1 for c in cases_summary if c["tables_ok"]),
            "total": len(cases_summary),
        },
        "error_handling_accuracy": {
            "handled_honestly": sum(1 for n in negative_cases if n["handled_honestly"]),
            "total": len(negative_cases),
        },
        "extraction_failures": sum(1 for c in cases_summary if not c["status_ok"]),
        "all_runs_latency_ms": summarize_latencies_ms(all_latencies),
        "positive_cases": cases_summary,
        "negative_cases": negative_cases,
    }


def evaluate_scanned_pdf_ocr(*, repeats: int = 3) -> dict[str, Any]:
    """Evaluate local Tesseract CLI OCR on controlled synthetic scanned-style PDFs."""
    available = TesseractCLIOCRBackend.is_available()
    if not available:
        return {
            "evaluation_type": "controlled_synthetic_ocr",
            "ocr_available": False,
            "status": "not_evaluated",
            "reason": "Local tesseract or pdftoppm binaries are unavailable on this host.",
        }

    ocr_backend = TesseractCLIOCRBackend(language="eng+fra")
    languages = ocr_backend.list_languages()
    agent = build_default_multimodal_pdf_agent(language="eng+fra")

    scanned_cases = [
        _FieldCase(
            case_id="scanned_bilingual_single_page",
            filename="scanned_bilingual_single_page.pdf",
            pages_lines=[
                [
                    "AUTO REPAIR ESTIMATE / DEVIS DE REPARATION",
                    "Reference: DEV-OCR-EVAL-01",
                    "Vehicle: Peugeot 208",
                    "Zone: portiere avant gauche",
                    "Montant total TTC: 1850 EUR",
                    "Date du devis: 2026-11-18",
                ]
            ],
            expected_status="ocr_extracted",
            expected_doc_type="repair_estimate",
            expected_fields={
                "reference": "DEV-OCR-EVAL-01",
                "vehicle_model": "Peugeot 208",
                "damaged_zone": "portiere avant gauche",
                "amount_eur": 1850.0,
                "estimate_date": "2026-11-18",
            },
            expected_missing_fields=[],
            expected_page_count=1,
        ),
        _FieldCase(
            case_id="scanned_french_multipage",
            filename="scanned_french_multipage.pdf",
            pages_lines=[
                [
                    "DEVIS DE REPARATION CARROSSERIE",
                    "Reference: DEV-OCR-FR-02",
                    "Vehicule: Renault Clio V",
                    "Police: POL-SYN-AUTO-001",
                ],
                [
                    "DETAIL DES TRAVAUX",
                    "Zone: aile avant gauche",
                    "Montant total TTC: 2150 EUR",
                    "Date du devis: 2026-11-19",
                ],
            ],
            expected_status="ocr_extracted",
            expected_doc_type="repair_estimate",
            expected_fields={
                "reference": "DEV-OCR-FR-02",
                "vehicle_model": "Renault Clio V",
                "policy_id": "POL-SYN-AUTO-001",
                "damaged_zone": "aile avant gauche",
                "amount_eur": 2150.0,
                "estimate_date": "2026-11-19",
            },
            expected_missing_fields=[],
            expected_page_count=2,
        ),
        _FieldCase(
            case_id="scanned_english_decimal_amount",
            filename="scanned_english_decimal_amount.pdf",
            pages_lines=[
                [
                    "AUTO REPAIR ESTIMATE",
                    "Reference: DEV-OCR-EN-03",
                    "Vehicle: Citroen C3",
                    "Damaged Zone: front bumper",
                    "Total Amount TTC: 2450.75 EUR",
                    "Estimate Date: 2026-11-21",
                ]
            ],
            expected_status="ocr_extracted",
            expected_doc_type="repair_estimate",
            expected_fields={
                "reference": "DEV-OCR-EN-03",
                "vehicle_model": "Citroen C3",
                "damaged_zone": "front bumper",
                "amount_eur": 2450.75,
                "estimate_date": "2026-11-21",
            },
            expected_missing_fields=[],
            expected_page_count=1,
        ),
        _FieldCase(
            case_id="scanned_partial_missing_fields",
            filename="scanned_partial_missing_fields.pdf",
            pages_lines=[
                [
                    "DEVIS DE REPARATION INCOMPLET",
                    "Reference: DEV-OCR-PART-04",
                    "Zone: pare-chocs arriere",
                ]
            ],
            expected_status="partial",
            expected_doc_type="repair_estimate",
            expected_fields={
                "reference": "DEV-OCR-PART-04",
                "damaged_zone": "pare-chocs arriere",
            },
            expected_missing_fields=["amount_eur", "estimate_date"],
            expected_page_count=1,
        ),
    ]

    case_results: list[dict[str, Any]] = []
    negative_results: list[dict[str, Any]] = []
    all_ocr_latencies: list[float] = []
    total_char_edits = 0
    total_ref_chars = 0
    total_word_edits = 0
    total_ref_words = 0

    with tempfile.TemporaryDirectory(prefix="vericlaim_eval_ocr_") as tmp_dir:
        tmp = Path(tmp_dir)
        for case in scanned_cases:
            pdf_path = tmp / case.filename
            _render_scanned_pdf(case.pages_lines, pdf_path)

            # Verify strictly 0 native pypdf characters so OCR genuinely executed.
            native_chars = sum(
                len((p.extract_text() or "").strip()) for p in PdfReader(pdf_path).pages
            )

            # Transcription CER / WER against exact known reference text.
            reference_text = "\n".join(line for page in case.pages_lines for line in page)
            raw_ocr_text, _, ocr_conf = ocr_backend.extract_text(pdf_path)
            cer_metrics = compute_cer(reference_text, raw_ocr_text, normalize=True)
            wer_metrics = compute_wer(reference_text, raw_ocr_text)
            total_char_edits += int(cer_metrics["edit_distance"])
            total_ref_chars += int(cer_metrics["reference_length"])
            total_word_edits += int(wer_metrics["edit_distance"])
            total_ref_words += int(wer_metrics["reference_length"])

            # Full PDFAnalysisAgent structured extraction & repeated latency.
            field_res, raw_ocr_lats = _evaluate_field_extraction(
                agent, pdf_path, case, repeats=repeats
            )
            field_res["native_pypdf_chars"] = native_chars
            field_res["ocr_reported_confidence"] = round(float(ocr_conf), 4)
            field_res["transcription_cer"] = cer_metrics
            field_res["transcription_wer"] = wer_metrics
            case_results.append(field_res)
            all_ocr_latencies.extend(raw_ocr_lats)

        # Negative case 1: Scanned PDF with OCR disabled (ocr_backend=None)
        sample_scanned = tmp / "scanned_bilingual_single_page.pdf"
        no_ocr_agent = PDFAnalysisAgent(ocr_backend=None)
        t0 = time.perf_counter()
        no_ocr_out = no_ocr_agent.analyze(sample_scanned, source_ref="scanned_no_ocr.pdf")
        negative_results.append(
            {
                "case_id": "scanned_without_ocr_backend",
                "expected_status": "scanned_ocr_required",
                "actual_status": no_ocr_out.status,
                "is_scanned": no_ocr_out.is_scanned,
                "ocr_applied": no_ocr_out.ocr_applied,
                "handled_honestly": (
                    no_ocr_out.status == "scanned_ocr_required"
                    and no_ocr_out.is_scanned is True
                    and no_ocr_out.ocr_applied is False
                ),
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 3),
            }
        )

        # Negative case 2: Real OCR failure (invalid Tesseract language code)
        failing_ocr_agent = PDFAnalysisAgent(
            ocr_backend=TesseractCLIOCRBackend(language="nonexistent_lang_xyz")
        )
        t0 = time.perf_counter()
        fail_ocr_out = failing_ocr_agent.analyze(sample_scanned, source_ref="scanned_bad_lang.pdf")
        negative_results.append(
            {
                "case_id": "scanned_ocr_runtime_failure",
                "expected_status": "scanned_ocr_required",
                "actual_status": fail_ocr_out.status,
                "is_scanned": fail_ocr_out.is_scanned,
                "ocr_applied": fail_ocr_out.ocr_applied,
                "errors": fail_ocr_out.errors,
                "handled_honestly": (
                    fail_ocr_out.status == "scanned_ocr_required"
                    and fail_ocr_out.is_scanned is True
                    and fail_ocr_out.ocr_applied is False
                    and len(fail_ocr_out.errors) >= 1
                ),
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 3),
            }
        )

        # Negative case 3: Corrupt PDF passed to OCR-enabled agent
        corrupt_path = tmp / "corrupt_ocr.pdf"
        corrupt_path.write_bytes(b"CORRUPT_NOT_A_PDF")
        t0 = time.perf_counter()
        corrupt_out = agent.analyze(corrupt_path, source_ref="corrupt_ocr.pdf")
        negative_results.append(
            {
                "case_id": "corrupt_pdf_with_ocr_enabled",
                "expected_status": "failed",
                "actual_status": corrupt_out.status,
                "ocr_applied": corrupt_out.ocr_applied,
                "errors": corrupt_out.errors,
                "handled_honestly": (
                    corrupt_out.status == "failed" and corrupt_out.ocr_applied is False
                ),
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 3),
            }
        )

    fields_matched = sum(c["fields_matched"] for c in case_results)
    fields_total = sum(c["fields_total"] for c in case_results)
    per_field_totals: dict[str, dict[str, int]] = {}
    for c in case_results:
        for fname, info in c["field_checks"].items():
            bucket = per_field_totals.setdefault(fname, {"matched": 0, "total": 0})
            bucket["total"] += 1
            if info["exact_match"]:
                bucket["matched"] += 1

    return {
        "evaluation_type": "controlled_synthetic_ocr",
        "scope_warning": (
            "Measured on clean synthetic Pillow-rendered image-only PDFs (200 DPI, sans-serif font) "
            "with known exact reference transcriptions. This is a controlled synthetic benchmark, "
            "NOT a real-world noisy/skewed/handwritten repair-estimate OCR accuracy benchmark."
        ),
        "ocr_available": True,
        "ocr_engine": ocr_backend.ocr_name,
        "ocr_version": ocr_backend.ocr_version,
        "ocr_language": "eng+fra",
        "installed_languages": languages,
        "repeats_per_document": repeats,
        "positive_documents_evaluated": len(case_results),
        "negative_documents_evaluated": len(negative_results),
        "corpus_transcription_metrics": {
            "cer": round(total_char_edits / total_ref_chars, 6) if total_ref_chars else None,
            "cer_edit_distance": total_char_edits,
            "cer_reference_chars": total_ref_chars,
            "wer": round(total_word_edits / total_ref_words, 6) if total_ref_words else None,
            "wer_edit_distance": total_word_edits,
            "wer_reference_words": total_ref_words,
            "whitespace_normalized": True,
        },
        "aggregate_field_extraction": {
            "matched": fields_matched,
            "total": fields_total,
            "exact_match_rate": (
                round(fields_matched / fields_total, 6) if fields_total else None
            ),
            "per_field": {
                k: {
                    "matched": v["matched"],
                    "total": v["total"],
                    "exact_match_rate": round(v["matched"] / v["total"], 6),
                }
                for k, v in per_field_totals.items()
            },
        },
        "document_type_accuracy": {
            "matched": sum(1 for c in case_results if c["document_type_ok"]),
            "total": len(case_results),
        },
        "page_reference_accuracy": {
            "matched": sum(1 for c in case_results if c["page_references_ok"]),
            "total": len(case_results),
        },
        "missing_field_detection_accuracy": {
            "matched": sum(1 for c in case_results if c["missing_fields_ok"]),
            "total": len(case_results),
        },
        "error_handling_accuracy": {
            "handled_honestly": sum(1 for n in negative_results if n["handled_honestly"]),
            "total": len(negative_results),
        },
        "ocr_failures_on_valid_docs": sum(1 for c in case_results if not c["status_ok"]),
        "all_runs_latency_ms": summarize_latencies_ms(all_ocr_latencies),
        "positive_cases": case_results,
        "negative_cases": negative_results,
        "real_world_ocr_benchmark": {
            "status": "not_evaluated",
            "reason": (
                "No independent corpus of real-world scanned insurance repair estimates with "
                "ground-truth transcriptions exists in this repository."
            ),
        },
    }
