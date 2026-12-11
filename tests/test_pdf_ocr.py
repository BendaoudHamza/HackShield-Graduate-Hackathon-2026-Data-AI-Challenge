"""PDF and scanned-PDF quotes (D-07): type detection, extraction, OCR, and the decisions they lead to.

Fixtures come from data/fixtures/build_fixtures.py (generated from the kit's repair-estimate.txt). OCR tests are
skipped when the "ocr" extra is not installed.
"""

import importlib.util
import shutil
from pathlib import Path

import pytest

from tests.conftest import ROOT, SAMPLE
from vericlaim.ingest.filetype import detect
from vericlaim.specialists.document import extract_fields

FIXTURES = ROOT / "data" / "fixtures"
TXT_FIELDS = extract_fields((SAMPLE / "repair-estimate.txt").read_text(encoding="utf-8"))
KEY_FIELDS = ("kind", "amount_eur", "date", "zones")
HAS_OCR = all(importlib.util.find_spec(m) for m in ("rapidocr_onnxruntime", "pypdfium2"))
needs_ocr = pytest.mark.skipif(not HAS_OCR, reason='OCR extra not installed (pip install -e ".[ocr]")')


def _key(fields: dict) -> dict:
    return {k: fields[k] for k in KEY_FIELDS}


def _swap_quote(fixture: str):
    """mutate() for make_case: replace the claim's .txt quote with a fixture file."""

    def mutate(claim: dict, files: Path) -> None:
        shutil.copy(FIXTURES / fixture, files / fixture)
        claim["attachments"] = [f"files/{fixture}" if p.endswith("repair-estimate.txt") else p
                                for p in claim["attachments"]]

    return mutate


def _doc_stage(res):
    return next(s for s in res.store.stage_results if s.stage == "document_agent")


# --- fixtures are what the generator produces -------------------------------------------------------------------


@pytest.mark.parametrize("name", ["repair-estimate.pdf", "repair-estimate-truncated.pdf",
                                  "repair-estimate-injection.txt", "repair-estimate-injection.pdf"])
def test_fixtures_are_up_to_date(tmp_path, name):
    """The text PDF is byte-stable (reportlab invariant mode); a stale committed fixture fails here."""
    pytest.importorskip("reportlab")
    import importlib

    spec = importlib.util.spec_from_file_location("build_fixtures", FIXTURES / "build_fixtures.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.build(tmp_path)
    assert (tmp_path / name).read_bytes() == (FIXTURES / name).read_bytes()


@pytest.mark.parametrize(("name", "expected_type", "readable"), [
    ("repair-estimate.pdf", "pdf_text", True),
    ("repair-estimate-scanned.pdf", "pdf_scanned", True),
    ("repair-estimate-scanned-lowdpi.pdf", "pdf_scanned", True),
    ("repair-estimate-truncated.pdf", "pdf_text", False),
])
def test_type_detected_from_content(name, expected_type, readable):
    detected, ok, _note = detect((FIXTURES / name).read_bytes())
    assert (detected, ok) == (expected_type, readable)


def test_text_pdf_extraction_matches_txt():
    from pypdf import PdfReader

    text = "\n".join(p.extract_text() or "" for p in PdfReader(FIXTURES / "repair-estimate.pdf").pages)
    assert _key(extract_fields(text)) == _key(TXT_FIELDS)


@needs_ocr
def test_ocr_on_scan_matches_txt():
    from vericlaim.specialists.ocr import ocr_pdf

    text, conf = ocr_pdf(FIXTURES / "repair-estimate-scanned.pdf")
    assert conf >= 0.9
    assert _key(extract_fields(text)) == _key(TXT_FIELDS)


# --- end to end: same claim, quote as text PDF / scan / degraded scan -------------------------------------------


def test_syn001_with_text_pdf_quote(make_case):
    res = make_case("CLM-SYN-001", _swap_quote("repair-estimate.pdf"))
    assert res.validation.valid, res.validation.errors
    d = res.decision
    assert (d.decision, d.route, d.fraud_risk, d.eligible_amount_eur) == ("covered", "automatic", "low", 1550)
    assert res.store.get("ev-quote-amount").method == "pdf_text"


@needs_ocr
def test_syn001_with_scanned_quote(make_case):
    res = make_case("CLM-SYN-001", _swap_quote("repair-estimate-scanned.pdf"))
    assert res.validation.valid, res.validation.errors
    d = res.decision
    assert (d.decision, d.route, d.eligible_amount_eur) == ("covered", "automatic", 1550)
    assert res.store.get("ev-quote-amount").method == "ocr"
    assert _doc_stage(res).status == "ok"


@needs_ocr
def test_syn003_fraud_still_detected_through_ocr(make_case):
    res = make_case("CLM-SYN-003", _swap_quote("repair-estimate-scanned.pdf"))
    assert res.validation.valid, res.validation.errors
    assert (res.decision.route, res.decision.fraud_risk) == ("fraud_review", "high")


@needs_ocr
def test_low_dpi_scan_never_decided_automatically_on_a_wrong_amount(make_case):
    """A poor scan may read or not; it must never yield an automatic decision on fields it did not read."""
    res = make_case("CLM-SYN-001", _swap_quote("repair-estimate-scanned-lowdpi.pdf"))
    assert res.validation.valid, res.validation.errors
    amount = res.store.get("ev-quote-amount")
    if amount is None or _doc_stage(res).status != "ok":
        assert res.decision.route == "human_review"
        assert res.decision.eligible_amount_eur is None
    else:
        assert amount.attributes["amount_eur"] == TXT_FIELDS["amount_eur"]


def test_truncated_pdf_goes_to_human_review(make_case):
    res = make_case("CLM-SYN-001", _swap_quote("repair-estimate-truncated.pdf"))
    assert res.validation.valid, res.validation.errors
    assert res.decision.route == "human_review"
    assert "low_quality" in res.decision.error_states
    assert res.store.get("ev-quote-unreadable") is not None
    assert "C-03" in res.decision.citations


def test_ocr_unavailable_fails_gracefully(make_case, monkeypatch):
    """Without the OCR extra (or if the engine crashes) the scan is reported, not silently dropped."""
    import vericlaim.specialists.ocr as ocr

    def boom(_path, **_kw):
        raise ImportError("rapidocr_onnxruntime not installed")

    monkeypatch.setattr(ocr, "ocr_pdf", boom)
    res = make_case("CLM-SYN-001", _swap_quote("repair-estimate-scanned.pdf"))
    assert res.validation.valid, res.validation.errors
    assert res.decision.route == "human_review"
    assert "extraction_failed" in res.decision.error_states
    assert res.store.get("ev-quote-unreadable").attributes["reason"] == "ImportError"
