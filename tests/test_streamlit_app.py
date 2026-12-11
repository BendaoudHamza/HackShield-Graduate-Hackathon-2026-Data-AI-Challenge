"""Interface tests: drive streamlit_app.py headlessly with Streamlit's AppTest."""

from datetime import date
import io
from pathlib import Path
import unittest

from PIL import Image
from streamlit.testing.v1 import AppTest


APP = str(Path(__file__).resolve().parent.parent / "streamlit_app.py")
SAMPLES = Path(__file__).resolve().parent.parent / "data" / "sample-claim"


def png(color):
    buffer = io.BytesIO()
    Image.new("RGB", (640, 480), color).save(buffer, format="PNG")
    return buffer.getvalue()


def metrics(at):
    return {metric.label: metric.value for metric in at.metric}


def texts(at):
    """Everything the page says: alerts, the numbered reasons, captions and the letter."""
    alerts = [a.value for kind in ("success", "warning", "error", "info") for a in getattr(at, kind)]
    prose = [m.value for m in at.markdown] + [c.value for c in at.caption]
    return " ".join(alerts + prose + [code.value for code in at.code])


class OfficialClaimsInterfaceTests(unittest.TestCase):
    def test_every_official_claim_and_tab_renders(self):
        expected = {
            "CLM-SYN-001": ("Couvert", "Automatique", "1 550 €"),
            "CLM-SYN-002": ("Non tranché", "Revue humaine", "—"),
            "CLM-SYN-003": ("Non tranché", "Revue fraude", "—"),
            "CLM-SYN-004": ("Non couvert", "Automatique", "—"),
        }
        at = AppTest.from_file(APP, default_timeout=60).run()
        for option in at.selectbox(key="claim").options:
            claim = option.split(" ")[0]
            with self.subTest(claim=claim):
                at.selectbox(key="claim").select(option).run()
                self.assertFalse(at.exception)
                shown = metrics(at)
                self.assertEqual((shown["Décision"], shown["Route"], shown["Montant pris en charge"]), expected[claim])
                self.assertEqual(len(at.code), 1, "the letter tab must render")
                self.assertTrue(at.dataframe, "the evidence table must render")
                self.assertEqual(len(at.json), 1)
                self.assertIn("Pourquoi cette décision", texts(at))
                self.assertEqual(len(at.get("download_button")), 1, "the JSON download must be offered")
                expected_pictures = 0 if claim == "CLM-SYN-004" else 1
                self.assertEqual(len(at.get("image")), expected_pictures, "the claim's illustration is shown")

    def test_mode_title_and_french_formatting(self):
        at = AppTest.from_file(APP, default_timeout=60).run()
        self.assertEqual(at.subheader[0].value, "Dossier officiel CLM-SYN-001")
        constats = " ".join(at.dataframe[0].value["Constat"])
        self.assertIn("datée du 17/11/2026", constats)
        self.assertIn("1 850 €", constats)
        self.assertIn("dommages collision", constats)
        self.assertNotIn("2026-11-17", constats)
        self.assertNotIn("1850 EUR", constats)

    def test_status_band_and_reasons_follow_the_design(self):
        at = AppTest.from_file(APP, default_timeout=60).run()
        at.selectbox(key="claim").select(at.selectbox(key="claim").options[2]).run()
        self.assertFalse(at.exception)
        self.assertIn("ni accepté ni refusé", at.error[0].value)
        page = texts(at)
        self.assertIn("Le devis est antérieur au sinistre déclaré", page)
        self.assertIn("Un score élevé n'accuse personne", page)
        self.assertIn(":blue-badge[C-04]", page)
        self.assertEqual(at.header[0].value, "Vérifications avant toute décision")


class NewClaimInterfaceTests(unittest.TestCase):
    def analyse(self, uploads=(), samples=(), **fields):
        at = AppTest.from_file(APP, default_timeout=60).run()
        at.segmented_control(key="mode").set_value("Nouveau dossier").run()
        for key, value in fields.items():
            at.get_by_key(key).set_value(value)
        if samples:
            at.multiselect(key="new_samples").set_value(list(samples))
        for name, content in uploads:
            at.file_uploader(key="new_uploads").upload(name, content)
        at.button(key="analyse").click().run()
        self.assertFalse(at.exception)
        self.assertEqual(at.subheader[0].value, "Nouveau dossier · résultat de ton analyse")
        return at

    def test_form_invites_before_analysis(self):
        at = AppTest.from_file(APP, default_timeout=60).run()
        at.segmented_control(key="mode").set_value("Nouveau dossier").run()
        self.assertFalse(at.exception)
        self.assertFalse(at.metric)
        self.assertIn("Analyser le dossier", at.info[0].value)

    def test_default_form_with_sample_files_is_covered(self):
        at = self.analyse(samples=["damage-left-side.svg", "repair-estimate.txt"])
        self.assertEqual(metrics(at)["Décision"], "Couvert")
        self.assertEqual(metrics(at)["Montant pris en charge"], "1 550 €")

    def test_routes_for_typical_cases(self):
        estimate = ["repair-estimate.txt"]
        cases = {
            "no attachment": ({}, (), "Revue humaine"),
            "mechanical failure": ({"new_type": "mechanical_failure"}, estimate, "Automatique"),
            "theft": ({"new_type": "theft"}, estimate, "Revue humaine"),
            "unknown policy": ({"new_policy": "POL-INCONNUE"}, estimate, "Revue humaine"),
            "before the policy": ({"new_date": date(2025, 6, 1)}, estimate, "Automatique"),
            "estimate predates incident": ({"new_date": date(2026, 11, 25)}, estimate, "Revue fraude"),
            "inflated amount": ({"new_amount": 9800}, estimate, "Revue fraude"),
            "front impact vs side image": ({"new_description": "Front impact at low speed."},
                                           ["damage-left-side.svg", *estimate], "Revue humaine"),
        }
        for name, (fields, samples, route) in cases.items():
            with self.subTest(case=name):
                self.assertEqual(metrics(self.analyse(samples=samples, **fields))["Route"], route)

    def test_amount_with_cents_is_shown_exactly(self):
        estimate = "Zone: portiere avant gauche\nMontant total TTC: 1 850,50 EUR\nDate du devis: 18/11/2026\n"
        at = self.analyse(uploads=[("devis.txt", estimate.encode())])
        self.assertEqual(metrics(at)["Montant pris en charge"], "1 550,50 €")
        self.assertIn("1 550,50 EUR", texts(at))

    def test_missing_description_goes_to_human_review(self):
        at = self.analyse(samples=["repair-estimate.txt"], new_description="")
        self.assertEqual(metrics(at)["Route"], "Revue humaine")
        self.assertIn("description", texts(at))

    def test_zero_declared_amount_is_not_a_fraud_signal(self):
        at = self.analyse(samples=["repair-estimate.txt"], new_amount=0)
        self.assertEqual(metrics(at)["Route"], "Automatique")
        self.assertEqual(metrics(at)["Risque de fraude"], "Faible")

    def test_unusable_uploaded_photos_are_named_and_reviewed(self):
        for name, content in (("sombre.png", png("black")), ("casse.jpg", b"not an image")):
            with self.subTest(photo=name):
                at = self.analyse(samples=["repair-estimate.txt"], uploads=[(name, content)])
                self.assertEqual(metrics(at)["Route"], "Revue humaine")
                self.assertIn(f"Redemander la photo {name}", texts(at))
                self.assertNotIn("../uploads/", texts(at))

    def test_analysed_pictures_are_shown_but_never_uploaded_svg(self):
        at = self.analyse(samples=["repair-estimate.txt"], uploads=[("voiture.png", png("#777777"))])
        self.assertEqual(len(at.get("image")), 1, "the uploaded photo is shown in the Images tab")
        svg = b'<svg xmlns="http://www.w3.org/2000/svg" width="400" height="300"><text>DONNEE SYNTHETIQUE</text></svg>'
        at = self.analyse(samples=["repair-estimate.txt"], uploads=[("piece.svg", svg)])
        self.assertEqual(len(at.get("image")), 0, "an uploaded SVG is never rendered")

    def test_dangerous_svg_is_refused(self):
        evil = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script><text>DONNEE SYNTHETIQUE</text></svg>'
        at = self.analyse(samples=["repair-estimate.txt"], uploads=[("evil.svg", evil)])
        self.assertEqual(metrics(at)["Route"], "Revue humaine")
        self.assertIn("invalide ou refusée", texts(at))

    def test_unreadable_or_duplicate_estimates_go_to_review(self):
        original = (SAMPLES / "repair-estimate.txt").read_bytes()
        cases = {
            "garbage pdf": [("devis.pdf", b"%PDF-1.4 garbage")],
            "empty file": [("vide.txt", b"")],
            "same name as the sample": [("repair-estimate.txt", original)],
        }
        for name, uploads in cases.items():
            with self.subTest(case=name):
                samples = ["repair-estimate.txt"] if name == "same name as the sample" else []
                self.assertEqual(metrics(self.analyse(samples=samples, uploads=uploads))["Route"], "Revue humaine")


if __name__ == "__main__":
    unittest.main()
