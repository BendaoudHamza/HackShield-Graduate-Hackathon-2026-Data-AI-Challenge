"""Integration with the real local model (skipped if weights are absent)."""
from vericlaim.config import DATA_DIR
from vericlaim.doc_classifier import ACCEPTED, REJECTED, get_service

from conftest import needs_doc_model


@needs_doc_model
def test_labels_read_from_config():
    st = get_service().status()
    assert st["available"] and "quote" in st["labels"].values()


@needs_doc_model
def test_synthetic_axa_quotation_accepted():
    v = get_service().classify_file(DATA_DIR / "sample-claim" / "repair-estimate.txt")
    assert v.status == ACCEPTED and v.model_label == "quote"


@needs_doc_model
def test_restaurant_receipt_rejected(tmp_path):
    p = tmp_path / "receipt.txt"
    p.write_text("RESTAURANT LE JARDIN\nTable 4 - Serveur : Karim\n2x Tajine poulet 140.00\nTOTAL TTC 165.00 MAD\n"
                 "Merci de votre visite")
    assert get_service().classify_file(p).status == REJECTED


@needs_doc_model
def test_scanned_png_goes_through_ocr(tmp_path):
    from PIL import Image, ImageDraw, ImageFont
    txt = (DATA_DIR / "sample-claim" / "repair-estimate.txt").read_text()
    img = Image.new("RGB", (1300, 420), "white")
    d = ImageDraw.Draw(img)
    try:
        f = ImageFont.truetype("DejaVuSans.ttf", 30)
    except OSError:
        f = ImageFont.load_default()
    d.multiline_text((30, 20), txt, fill="black", font=f, spacing=12)
    p = tmp_path / "scan.png"
    img.save(p)
    v = get_service().classify_file(p)
    assert v.extraction_method == "ocr" and v.status == ACCEPTED
