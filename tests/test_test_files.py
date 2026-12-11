"""The ready-to-upload files in fichiers-de-test/ give the results their guide promises."""

import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from tools.make_test_files import build
from vericlaim.pipeline import analyze_claim


ROOT = Path(__file__).resolve().parent.parent


class TestFilesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = TemporaryDirectory()
        cls.files = Path(cls.temp.name) / "files"
        build(cls.files)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def run_claim(self, names, amount=1850):
        with TemporaryDirectory() as temp:
            data = Path(temp) / "data"
            dataset = data / "synthetic-dataset"
            shutil.copytree(ROOT / "data" / "synthetic-dataset", dataset)
            (data / "uploads").mkdir()
            for name in names:
                shutil.copyfile(self.files / name, data / "uploads" / name)
            claim = {
                "claim_id": "T", "policy_id": "POL-SYN-AUTO-001",
                "incident": {"date": "2026-11-17", "type": "collision", "description": "Lateral impact while parking."},
                "estimated_amount_eur": amount, "attachments": [f"../uploads/{n}" for n in names],
            }
            (dataset / "claims.json").write_text(json.dumps([claim]), encoding="utf-8")
            decision = analyze_claim(dataset, "T")["decision"]
            return decision["route"], decision["eligible_amount_eur"]

    def test_documented_results(self):
        cases = {
            ("devis-ok.txt",): ("automatic", 1550),
            ("devis-ok.txt", "photo-voiture.jpg"): ("automatic", 1550),
            ("devis-scanne.pdf",): ("automatic", 1550),
            ("devis-incomplet.txt",): ("human_review", None),
            ("devis-avant-accident.txt",): ("fraud_review", None),
            ("devis-autre-zone.txt",): ("fraud_review", None),
            ("devis-ok.txt", "photo-sombre.jpg"): ("human_review", None),
            ("devis-ok.txt", "photo-cassee.jpg"): ("human_review", None),
            ("devis-ok.txt", "photo-voiture.jpg", "photo-sombre.jpg"): ("automatic", 1550),
        }
        for names, expected in cases.items():
            with self.subTest(files=names):
                self.assertEqual(self.run_claim(list(names)), expected)

    def test_amount_with_cents(self):
        self.assertEqual(self.run_claim(["devis-centimes.txt"], amount=2340), ("automatic", 2040.5))

    def test_committed_files_match_the_generator(self):
        committed = ROOT / "fichiers-de-test"
        for name in ("devis-ok.txt", "devis-centimes.txt", "devis-avant-accident.txt"):
            self.assertEqual((committed / name).read_text(encoding="utf-8"), (self.files / name).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
