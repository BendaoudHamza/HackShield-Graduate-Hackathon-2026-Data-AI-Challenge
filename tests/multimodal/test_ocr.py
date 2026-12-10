from __future__ import annotations

import random

import numpy as np
import pytest

from backend.multimodal.document.fields import extract_fields
from backend.multimodal.ocr import benchmark, engines


# --- OCR-tolerant field extraction ----------------------------------------------------

def test_labels_tolerate_missing_spaces_and_fullwidth_colon():
    text = ("GARAGEFICTIF-DEVISDEREPARATION\nNumerodedevis:DEV-K6236\nDatedudevis：2026-11-18\n"
            "Modele:UtilitairefictifUT-5\nTotalHT:2025,40\nTotalTTC:2430,48")
    f = extract_fields(text)
    assert f.document_kind == "repair_estimate"
    assert f.get("document_reference") == "DEV-K6236"
    assert f.get("estimate_date") == "2026-11-18"
    total = f.get("total_amount")
    assert total["amount"] == 2430.48 and total["tax_basis"] == "TTC"


def test_ocr_confusions_fixed_only_on_ocr_text():
    text = "N∈de devis:DEV-A9438\nDated'emission:28/o2/2026\nTota1TTC:8o1,43\nTotalHT:667,86"
    f = extract_fields(text, ocr=True)
    assert f.get("document_reference") == "DEV-A9438"
    assert f.get("estimate_date") == "2026-02-28"
    assert f.get("total_amount")["amount"] == 801.43 and f.get("total_amount")["tax_basis"] == "TTC"
    assert f.fields["total_amount"].raw == "Tota1TTC:8o1,43"  # provenance keeps the raw OCR line
    native = extract_fields(text)  # native text: no silent rewriting
    assert native.get("estimate_date") is None


def test_ocr_fix_keeps_letters_in_references():
    assert extract_fields("Reference: DEV-oo1", ocr=True).get("document_reference") == "DEV-oo1"


def test_devise_is_not_a_devis():
    assert extract_fields("Devise: EUR").document_kind == "unknown"


# --- benchmark metrics -----------------------------------------------------------------

def test_levenshtein_and_text_metrics():
    assert benchmark.levenshtein("kitten", "sitting") == 3
    assert benchmark.levenshtein(["a", "b"], ["a", "c", "b"]) == 1
    m = benchmark.text_metrics("Total TTC: 12", "TotalTTC:12")
    assert m["cer_no_space"] == 0.0 and m["cer"] > 0 and m["wer"] > 0
    assert benchmark.text_metrics("a b", "a b") == {"cer": 0.0, "cer_no_space": 0.0, "wer": 0.0}


def test_corpus_is_deterministic_and_fictitious():
    a = benchmark.make_document(random.Random(benchmark.SEED), 0)
    b = benchmark.make_document(random.Random(benchmark.SEED), 0)
    assert a == b
    assert "aucune donnée réelle" in a["lines"][1]
    assert any(l.startswith(("Montant total TTC", "Total TTC")) for l in a["lines"])


def test_field_scores_require_ttc_basis():
    truth = {"document_reference": "DEV-A1", "estimate_date": "2026-01-02", "total_ttc": 120.0, "vehicle": "Berline X"}
    f = extract_fields("Reference: DEV-A1\nDate: 02/01/2026\nVehicule: BerlineX\nTotal HT: 100,00 EUR")
    s = benchmark.field_scores(truth, f)
    assert s["document_reference"] and s["estimate_date"] and s["vehicle"]
    assert not s["total_ttc"]  # an HT total must not count as the TTC total


# --- real engine (skipped when RapidOCR is not installed) ---------------------------------

@pytest.mark.skipif(not engines.rapidocr_available(), reason="rapidocr-onnxruntime non installe")
def test_rapidocr_reads_a_rendered_estimate_with_arena_enabled():
    from rapidocr_onnxruntime.utils import infer_engine

    assert getattr(infer_engine.OrtInferSession._init_sess_opts, "_mm_patched", False)
    page = benchmark.render_page(["DEVIS DE REPARATION", "x", "Reference: DEV-B7014", "Total TTC: 1664,24 EUR"],
                                 "arial.ttf", dpi=150)
    res = engines.run_rapidocr(np.asarray(page.convert("RGB")))
    f = extract_fields(res.text)
    assert f.get("document_reference") == "DEV-B7014"
    assert f.get("total_amount")["amount"] == 1664.24
