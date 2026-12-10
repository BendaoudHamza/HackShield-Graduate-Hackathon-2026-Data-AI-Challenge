"""Unit tests of the decision rule with an injected predictor (no model needed)."""
from vericlaim.doc_classifier import ACCEPTED, MANUAL_REVIEW, REJECTED, DocumentClassifierService, automotive_context

AXA = open(__import__("vericlaim.config", fromlist=["x"]).DATA_DIR / "sample-claim" / "repair-estimate.txt").read()
RECEIPT = "RESTAURANT LE JARDIN\nTable 4 Serveur Karim\nTajine 140\nTOTAL TTC 165 MAD\nMerci de votre visite"
WEB_QUOTE = "DEVIS N 118 Agence web creation site vitrine 8000 MAD total TTC"


def svc(label, p):
    return DocumentClassifierService(predictor=lambda t: [(label, p), ("other", 1 - p)])


def test_automotive_quote_accepted():
    assert svc("quote", 0.99).classify_text(AXA).status == ACCEPTED


def test_receipt_rejected_even_if_model_says_quote():
    assert svc("quote", 0.95).classify_text(RECEIPT).status == REJECTED


def test_non_automotive_quote_rejected():
    v = svc("quote", 0.99).classify_text(WEB_QUOTE)
    assert v.status == REJECTED and "sans contexte automobile" in " ".join(v.reasons)


def test_auto_context_but_model_disagrees_goes_to_manual_review():
    assert svc("shipping_order", 0.99).classify_text(AXA).status == MANUAL_REVIEW


def test_empty_text_manual_review():
    assert svc("quote", 0.99).classify_text("   ").status == MANUAL_REVIEW


def test_unreadable_file_manual_review(tmp_path):
    bad = tmp_path / "x.pdf"
    bad.write_bytes(b"%PDF-1.4 garbage")
    assert svc("quote", 0.99).classify_file(bad).status == MANUAL_REVIEW


def test_context_never_extracts_human_fields():
    v = svc("quote", 0.99).classify_text(AXA).to_dict()
    for k in ("vehicle_model", "damaged_area", "claimed_amount", "quotation_date"):
        assert k not in v and k not in v["context"]


def test_lexicon():
    assert automotive_context(AXA).auto_score >= 5
    assert automotive_context(RECEIPT).negative_category == "restaurant_receipt"
