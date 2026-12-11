"""OCR fallback of the document agent (Task 03.1).

Most tests replace Tesseract with a fake so they run anywhere. The last test
uses the real engine and is skipped when Tesseract (with French data) is absent.
"""

from pathlib import Path

import pymupdf
import pytest

from vericlaim.agents import document
from vericlaim.agents import ocr as ocr_module
from vericlaim.agents.document import TextExtractionError, extract_text
from vericlaim.agents.ocr import OcrError, OcrResult, OcrUnavailableError
from vericlaim.config import DATA_DIR, DEFAULT_OCR_LANG, Settings, get_settings
from vericlaim.intake import intake_claim, load_policies

ESTIMATE_TEXT = (DATA_DIR / "sample-claim" / "repair-estimate.txt").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def policies():
    return load_policies()


@pytest.fixture
def settings(tmp_path):
    return Settings(llm_api_key=None, llm_model=None, runs_dir=tmp_path)


def make_scanned_pdf(path: Path, *page_texts: str | None, digital: tuple[int, ...] = ()) -> Path:
    """A PDF whose pages are images (no text layer), except the 0-based pages listed in ``digital``."""
    out = pymupdf.open()
    for n, text in enumerate(page_texts):
        page = out.new_page()
        if n in digital:
            page.insert_text((72, 72), text or "", fontsize=11)
            continue
        src = pymupdf.open()
        src_page = src.new_page()
        if text:
            y = 72
            for line in text.splitlines():
                src_page.insert_text((72, y), line, fontsize=12)
                y += 18
        page.insert_image(page.rect, pixmap=src_page.get_pixmap(dpi=200))
        src.close()
    out.save(path)
    out.close()
    return path


class FakeOcr:
    """Stands in for ``ocr_image``: returns fixed results and records the calls."""

    def __init__(self, *results):
        self.results = list(results)
        self.calls = []

    def __call__(self, image, *, lang, tesseract_cmd=None, timeout=60):
        self.calls.append({"size": image.size, "lang": lang, "cmd": tesseract_cmd})
        result = self.results.pop(0) if len(self.results) > 1 else self.results[0]
        if isinstance(result, Exception):
            raise result
        return result


def run_on(tmp_path, policies, settings, *files):
    raw = {"claim_id": "CLM-OCR", "policy_id": "POL-SYN-AUTO-001",
           "incident": {"date": "2026-11-17", "type": "mechanical_failure", "description": "x"},
           "estimated_amount_eur": 1850, "attachments": list(files)}
    intake = intake_claim(raw, policies=policies, base_dir=tmp_path, allowed_root=tmp_path)
    assert intake.can_proceed, intake.errors
    return {e.evidence_id: e for e in document.run(intake, settings=settings)}


# --- Fixture sanity --------------------------------------------------------------


def test_scanned_fixture_has_no_digital_text(tmp_path):
    with pymupdf.open(make_scanned_pdf(tmp_path / "scan.pdf", ESTIMATE_TEXT)) as doc:
        assert doc[0].get_text().strip() == ""


# --- Fallback logic (fake Tesseract) ---------------------------------------------


def test_scanned_pdf_is_read_with_ocr(tmp_path, policies, settings, monkeypatch):
    fake = FakeOcr(OcrResult(text=ESTIMATE_TEXT, confidence=0.91, words=30))
    monkeypatch.setattr(document, "ocr_image", fake)
    make_scanned_pdf(tmp_path / "scan.pdf", ESTIMATE_TEXT)
    evs = run_on(tmp_path, policies, settings, "scan.pdf")

    assert len(fake.calls) == 1 and fake.calls[0]["lang"] == DEFAULT_OCR_LANG
    doc_ev = evs["ev-pdf-document"]
    assert doc_ev.status == "ok" and doc_ev.attributes["document_type"] == "repair_estimate"
    assert doc_ev.attributes["extraction_method"] == "ocr:tesseract"
    assert doc_ev.attributes["ocr_pages"] == [1] and doc_ev.attributes["ocr_confidence"] == 0.91
    amount = evs["ev-pdf-estimate-amount"]
    assert amount.attributes["amount_eur"] == 1850 and amount.status == "ok"
    assert amount.confidence == 0.91  # OCR confidence, below the 0.99 regex confidence
    assert amount.source_ref == "scan.pdf#page=1&field=Montant total TTC"
    assert evs["ev-pdf-estimate-date"].attributes["estimate_date"] == "2026-11-18"


def test_ocr_confidence_is_capped_at_regex_confidence(tmp_path, policies, settings, monkeypatch):
    monkeypatch.setattr(document, "ocr_image", FakeOcr(OcrResult(text=ESTIMATE_TEXT, confidence=1.0, words=30)))
    make_scanned_pdf(tmp_path / "scan.pdf", ESTIMATE_TEXT)
    assert run_on(tmp_path, policies, settings, "scan.pdf")["ev-pdf-estimate-amount"].confidence == 0.99


def test_low_ocr_confidence_marks_facts_low_quality(tmp_path, policies, settings, monkeypatch):
    monkeypatch.setattr(document, "ocr_image", FakeOcr(OcrResult(text=ESTIMATE_TEXT, confidence=0.42, words=30)))
    make_scanned_pdf(tmp_path / "scan.pdf", ESTIMATE_TEXT)
    evs = run_on(tmp_path, policies, settings, "scan.pdf")
    for evidence_id in ("ev-pdf-document", "ev-pdf-estimate-amount", "ev-pdf-estimate-date"):
        assert evs[evidence_id].status == "low_quality", evidence_id
        assert evs[evidence_id].confidence == 0.42


def test_ocr_text_missing_a_field_is_reported_not_invented(tmp_path, policies, settings, monkeypatch):
    unclear = ESTIMATE_TEXT.replace("Montant total TTC: 1850 EUR", "Mo#t@nt t0tal ~~ 18?0")
    monkeypatch.setattr(document, "ocr_image", FakeOcr(OcrResult(text=unclear, confidence=0.8, words=30)))
    make_scanned_pdf(tmp_path / "scan.pdf", ESTIMATE_TEXT)
    amount = run_on(tmp_path, policies, settings, "scan.pdf")["ev-pdf-estimate-amount"]
    assert amount.status == "extraction_failed" and amount.confidence == 0.0
    assert "amount_eur" not in amount.attributes


def test_digital_pdf_never_runs_ocr(tmp_path, settings, monkeypatch):
    monkeypatch.setattr(document, "ocr_image", FakeOcr(AssertionError("OCR must not run")))
    pdf = make_scanned_pdf(tmp_path / "digital.pdf", "Montant total TTC: 1850 EUR - devis de reparation",
                           digital=(0,))
    extracted = extract_text(pdf, settings)
    assert extracted.method == "pymupdf" and extracted.ocr_pages == () and extracted.ocr_confidence is None


def test_txt_never_runs_ocr(tmp_path, settings, monkeypatch):
    monkeypatch.setattr(document, "ocr_image", FakeOcr(AssertionError("OCR must not run")))
    (tmp_path / "e.txt").write_text(ESTIMATE_TEXT, encoding="utf-8")
    assert extract_text(tmp_path / "e.txt", settings).method == "text:utf-8-sig"


def test_mixed_pdf_ocr_only_on_scanned_page(tmp_path, settings, monkeypatch):
    fake = FakeOcr(OcrResult(text="Montant total TTC: 1850 EUR", confidence=0.88, words=5))
    monkeypatch.setattr(document, "ocr_image", fake)
    pdf = make_scanned_pdf(tmp_path / "mixed.pdf", "DEVIS DE REPARATION - Reference: DEV-001", "scan",
                           digital=(0,))
    extracted = extract_text(pdf, settings)
    assert len(fake.calls) == 1
    assert extracted.method == "pymupdf+ocr:tesseract" and extracted.ocr_pages == (2,)
    assert "DEV-001" in extracted.text and "1850" in extracted.text
    assert extracted.page is None  # fields span two pages


def test_tesseract_missing_reports_extraction_failed(tmp_path, policies, settings, monkeypatch):
    monkeypatch.setattr(document, "ocr_image",
                        FakeOcr(OcrUnavailableError("Tesseract executable not found (install it or set TESSERACT_CMD)")))
    make_scanned_pdf(tmp_path / "scan.pdf", ESTIMATE_TEXT, None)
    [doc_ev] = run_on(tmp_path, policies, settings, "scan.pdf").values()
    assert doc_ev.status == "extraction_failed" and doc_ev.confidence == 0.0
    assert "OCR failed" in doc_ev.attributes["reason"] and "TESSERACT_CMD" in doc_ev.attributes["reason"]


def test_ocr_error_on_one_page_keeps_digital_text(tmp_path, settings, monkeypatch):
    monkeypatch.setattr(document, "ocr_image", FakeOcr(OcrError("Tesseract failed: bad image")))
    pdf = make_scanned_pdf(tmp_path / "mixed.pdf", "Montant total TTC: 1850 EUR - devis de reparation", "scan",
                           digital=(0,))
    extracted = extract_text(pdf, settings)
    assert extracted.method == "pymupdf" and "1850" in extracted.text
    assert extracted.ocr_warning.startswith("OCR failed on page(s) 2")


def test_ocr_warning_is_kept_on_evidence(tmp_path, policies, settings, monkeypatch):
    monkeypatch.setattr(document, "ocr_image", FakeOcr(OcrUnavailableError("Tesseract executable not found")))
    make_scanned_pdf(tmp_path / "mixed.pdf", "DEVIS DE REPARATION\nMontant total TTC: 1850 EUR", "scan",
                     digital=(0,))
    doc_ev = run_on(tmp_path, policies, settings, "mixed.pdf")["ev-pdf-document"]
    assert doc_ev.status == "ok" and "Tesseract executable not found" in doc_ev.attributes["ocr_warning"]


def test_ocr_finding_nothing_is_reported(tmp_path, settings, monkeypatch):
    monkeypatch.setattr(document, "ocr_image", FakeOcr(OcrResult(text="", confidence=0.0, words=0)))
    with pytest.raises(TextExtractionError, match="OCR found no text either"):
        extract_text(make_scanned_pdf(tmp_path / "blank.pdf", None), settings)


def test_ocr_can_be_disabled(tmp_path, monkeypatch):
    monkeypatch.setattr(document, "ocr_image", FakeOcr(AssertionError("OCR must not run")))
    settings = Settings(llm_api_key=None, llm_model=None, runs_dir=tmp_path, ocr_min_chars=0)
    with pytest.raises(TextExtractionError, match="OCR is disabled"):
        extract_text(make_scanned_pdf(tmp_path / "scan.pdf", ESTIMATE_TEXT), settings)


def test_settings_reach_tesseract(tmp_path, policies, monkeypatch):
    fake = FakeOcr(OcrResult(text=ESTIMATE_TEXT, confidence=0.9, words=30))
    monkeypatch.setattr(document, "ocr_image", fake)
    make_scanned_pdf(tmp_path / "scan.pdf", ESTIMATE_TEXT)
    settings = Settings(llm_api_key=None, llm_model=None, runs_dir=tmp_path,
                        tesseract_cmd="C:/Tools/tesseract.exe", ocr_lang="eng")
    run_on(tmp_path, policies, settings, "scan.pdf")
    assert fake.calls[0]["cmd"] == "C:/Tools/tesseract.exe" and fake.calls[0]["lang"] == "eng"
    assert fake.calls[0]["size"][0] > 2000  # page rendered at 300 dpi (A4 width ~2480 px)


# --- Settings ----------------------------------------------------------------------


def test_ocr_settings_from_environment(monkeypatch):
    monkeypatch.setenv("TESSERACT_CMD", "C:/Program Files/Tesseract-OCR/tesseract.exe")
    monkeypatch.setenv("VERICLAIM_OCR_LANG", "eng")
    monkeypatch.setenv("VERICLAIM_OCR_MIN_CHARS", "5")
    s = get_settings()
    assert s.tesseract_cmd == "C:/Program Files/Tesseract-OCR/tesseract.exe"
    assert (s.ocr_lang, s.ocr_min_chars) == ("eng", 5)


def test_ocr_settings_defaults_and_bad_value(monkeypatch):
    monkeypatch.setenv("TESSERACT_CMD", "")
    monkeypatch.setenv("VERICLAIM_OCR_LANG", "")
    monkeypatch.setenv("VERICLAIM_OCR_MIN_CHARS", "many")
    s = get_settings()
    assert s.tesseract_cmd is None and s.ocr_lang == "fra+eng" and s.ocr_min_chars == 20


# --- ocr_image wrapper (pytesseract patched) -------------------------------------------


@pytest.fixture
def pytesseract():
    return pytest.importorskip("pytesseract")


def test_ocr_image_builds_lines_and_confidence(pytesseract, monkeypatch):
    data = {"text": ["", "Montant", "total", "", "1850", "EUR"],
            "conf": ["-1", "90", "80", "-1", "70", "60"],
            "block_num": [1, 1, 1, 1, 1, 1], "par_num": [1, 1, 1, 1, 1, 1], "line_num": [0, 1, 1, 1, 2, 2]}
    monkeypatch.setattr(pytesseract, "image_to_data", lambda *a, **k: data)
    result = ocr_module.ocr_image(object(), lang="fra")
    assert result.text == "Montant total\n1850 EUR"
    assert result.confidence == 0.75 and result.words == 4


@pytest.mark.parametrize(
    "error, expected, message",
    [
        ("not_found", OcrUnavailableError, "TESSERACT_CMD"),
        ("language", OcrUnavailableError, "language data"),
        ("other", OcrError, "Tesseract failed"),
        ("timeout", OcrError, "timed out"),
    ],
)
def test_ocr_image_errors(pytesseract, monkeypatch, error, expected, message):
    def boom(*args, **kwargs):
        if error == "not_found":
            raise pytesseract.TesseractNotFoundError()
        if error == "language":
            raise pytesseract.TesseractError(1, "Error opening data file fra.traineddata")
        if error == "other":
            raise pytesseract.TesseractError(1, "Image too small")
        raise RuntimeError("Tesseract process timeout")

    monkeypatch.setattr(pytesseract, "image_to_data", boom)
    with pytest.raises(expected, match=message):
        ocr_module.ocr_image(object(), lang="fra")


def test_tesseract_cmd_is_applied(pytesseract, monkeypatch):
    monkeypatch.setattr(pytesseract.pytesseract, "tesseract_cmd", "tesseract")
    monkeypatch.setattr(pytesseract, "image_to_data", lambda *a, **k: {"text": []})
    ocr_module.ocr_image(object(), lang="fra", tesseract_cmd="D:/ocr/tesseract.exe")
    assert pytesseract.pytesseract.tesseract_cmd == "D:/ocr/tesseract.exe"


# --- Real Tesseract (skipped when not installed) ------------------------------------


def _real_ocr_ready() -> bool:
    s = get_settings()
    return ocr_module.tesseract_available(s.tesseract_cmd) and "fra" in ocr_module.available_languages(s.tesseract_cmd)


@pytest.mark.skipif(not _real_ocr_ready(), reason="Tesseract with French language data is not installed")
def test_real_tesseract_reads_scanned_estimate(tmp_path, policies):
    make_scanned_pdf(tmp_path / "scan.pdf", ESTIMATE_TEXT)
    evs = run_on(tmp_path, policies, get_settings(), "scan.pdf")
    assert evs["ev-pdf-document"].attributes["extraction_method"] == "ocr:tesseract"
    assert evs["ev-pdf-estimate-amount"].attributes["amount_eur"] == 1850
    assert evs["ev-pdf-estimate-date"].attributes["estimate_date"] == "2026-11-18"
    assert 0 < evs["ev-pdf-estimate-amount"].confidence <= 0.99
