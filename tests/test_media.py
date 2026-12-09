"""Verify the PDF and image paths through the official claim pipeline."""

import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from vericlaim.pipeline import analyze_claim


DATA = Path(__file__).resolve().parent.parent / "data"


class MediaTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        data = Path(temporary.name) / "data"
        shutil.copytree(DATA, data)
        self.dataset = data / "synthetic-dataset"
        self.samples = data / "sample-claim"

    def set_attachments(self, filenames):
        path = self.dataset / "claims.json"
        claims = json.loads(path.read_text(encoding="utf-8"))
        claim = next(item for item in claims if item["claim_id"] == "CLM-SYN-001")
        claim["attachments"] = [f"../sample-claim/{name}" for name in filenames]
        path.write_text(json.dumps(claims), encoding="utf-8")

    def run_claim(self):
        return analyze_claim(self.dataset, "CLM-SYN-001")

    def test_searchable_pdf_produces_page_citations(self):
        writer = PdfWriter()
        add_text_page(writer, b"Date du devis: 18/11/2026")
        add_text_page(writer, b"Montant total TTC: 1 850,00 EUR")
        writer.write(self.samples / "estimate.pdf")
        self.set_attachments(["estimate.pdf", "damage-left-side.svg"])
        result = self.run_claim()
        estimate = next(
            item for item in result["evidence_store"]["evidences"]
            if item["evidence_id"] == "ev-doc-repair-estimate"
        )
        self.assertEqual(estimate["attributes"]["estimate_date_pages"], [1])
        self.assertEqual(estimate["attributes"]["amount_pages"], [2])
        self.assertTrue(estimate["source_ref"].endswith("#page=1,2"))
        self.assertIn(estimate["evidence_id"], result["decision"]["citations"])
        self.assertEqual(result["decision"]["eligible_amount_eur"], 1550)

    def test_pdf_without_text_goes_to_review(self):
        writer = PdfWriter()
        writer.add_blank_page(width=300, height=250)
        writer.write(self.samples / "estimate.pdf")
        self.set_attachments(["estimate.pdf"])
        result = self.run_claim()
        self.assertEqual(result["decision"]["route"], "human_review")
        self.assertIn("texte extractible", result["decision"]["explanation"])

    def test_scanned_estimate_ocr(self):
        scan = Image.new("RGB", (1550, 800), "white")
        draw = ImageDraw.Draw(scan)
        font = ImageFont.load_default(size=44)
        draw.text((90, 140), "Date du devis: 18/11/2026", font=font, fill="black")
        draw.text((90, 250), "Montant total TTC: 1850 EUR", font=font, fill="black")
        scan.save(self.samples / "scan.pdf", resolution=180)
        self.set_attachments(["scan.pdf"])
        result = self.run_claim()
        evidence = next(e for e in result["evidence_store"]["evidences"]
                        if e["evidence_id"] == "ev-doc-repair-estimate")
        self.assertEqual(evidence["attributes"]["ocr_pages"], [1])
        self.assertEqual(evidence["attributes"]["estimate_date"], "2026-11-18")
        self.assertEqual(result["decision"]["eligible_amount_eur"], 1550)

    def test_raster_quality_and_svg_are_observable(self):
        photo = Image.new("RGB", (640, 480), "#707070")
        drawing = ImageDraw.Draw(photo)
        drawing.rectangle((50, 50, 480, 400), fill="#c0c0c0")
        photo.save(self.samples / "photo.jpg")
        Image.new("RGB", (640, 480), "black").save(self.samples / "dark.png")
        self.set_attachments(["repair-estimate.txt", "photo.jpg", "dark.png", "damage-left-side.svg"])
        result = self.run_claim()
        images = {
            Path(item["source_ref"].split("#", 1)[0]).name: item["attributes"]
            for item in result["evidence_store"]["evidences"] if item["source_type"] == "image"
        }
        self.assertEqual(images["photo.jpg"]["status"], "ok")
        self.assertEqual(images["photo.jpg"]["width_px"], 640)
        self.assertEqual(images["photo.jpg"]["damage_assessment"], "evaluated")
        self.assertIsInstance(images["photo.jpg"]["damage_candidates"], list)
        self.assertEqual(images["dark.png"]["status"], "low_quality")
        self.assertEqual(images["damage-left-side.svg"]["status"], "ok")
        self.assertTrue(images["damage-left-side.svg"]["synthetic_annotation"])
        self.assertEqual(images["damage-left-side.svg"]["annotation_verdict"], "damage_marked")
        self.assertEqual(result["decision"]["decision"], "covered")


def add_text_page(writer, text):
    page = writer.add_blank_page(width=300, height=250)
    name = NameObject
    font = DictionaryObject({
        name("/Type"): name("/Font"),
        name("/Subtype"): name("/Type1"),
        name("/BaseFont"): name("/Helvetica"),
    })
    page[name("/Resources")] = DictionaryObject({
        name("/Font"): DictionaryObject({name("/F1"): font})
    })
    contents = DecodedStreamObject()
    contents.set_data(b"BT /F1 12 Tf 20 180 Td (" + text + b") Tj ET")
    page.replace_contents(contents)
