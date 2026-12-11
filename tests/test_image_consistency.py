"""Cross-checks between images, the declaration and the repair estimate."""

import json
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory
import unittest

from PIL import Image, ImageDraw

from vericlaim.image_consistency import _zone, assess_image_consistency
from vericlaim.pipeline import analyze_claim


DATA = Path(__file__).resolve().parent.parent / "data"
DATASET = DATA / "synthetic-dataset"


def enrich(result, dataset):
    """Add the zone attributes that the pipeline integration is expected to provide.

    ev-form-incident gets ``description`` from claims.json and
    ev-doc-repair-estimate gets ``damage_zone`` from the "Zone:" line of the estimate.
    """
    store = result["evidence_store"]
    claims = json.loads((dataset / "claims.json").read_text(encoding="utf-8"))
    claim = next(c for c in claims if c["claim_id"] == store["claim_id"])
    for fact in store["evidences"]:
        if fact["evidence_id"] == "ev-form-incident":
            fact["attributes"]["description"] = claim["incident"]["description"]
        if fact["evidence_id"] == "ev-doc-repair-estimate":
            text = (dataset / fact["source_ref"].split("#")[0]).read_text(encoding="utf-8")
            fact["attributes"]["damage_zone"] = re.search(r"^Zone:\s*(.+)$", text, re.M).group(1)
    return result


def codes(report):
    return [a["code"] for a in report["anomalies"]]


class ImageConsistencyTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        data = Path(temporary.name) / "data"
        for folder in ("sample-claim", "synthetic-dataset"):
            shutil.copytree(DATA / folder, data / folder)
        self.dataset = data / "synthetic-dataset"
        self.samples = data / "sample-claim"

    def claim_001(self, attachments, description=None):
        path = self.dataset / "claims.json"
        claims = json.loads(path.read_text(encoding="utf-8"))
        claim = next(c for c in claims if c["claim_id"] == "CLM-SYN-001")
        claim["attachments"] = [f"../sample-claim/{name}" for name in attachments]
        if description:
            claim["incident"]["description"] = description
        path.write_text(json.dumps(claims), encoding="utf-8")
        return enrich(analyze_claim(self.dataset, "CLM-SYN-001"), self.dataset)

    def save_dark_photo(self):
        Image.new("RGB", (640, 480), "black").save(self.samples / "dark.png")

    # --- CLM-SYN-002, the reference example ----------------------------------

    def test_claim_002_front_impact_bumper_view_and_missing_estimate(self):
        result = enrich(analyze_claim(DATASET, "CLM-SYN-002"), DATASET)
        report = assess_image_consistency(result["evidence_store"]["evidences"])

        self.assertEqual(report["status"], "inconsistent")
        self.assertTrue(report["requires_human_review"])
        self.assertFalse(report["affects_fraud_score"])
        self.assertEqual(report["declared_zone"]["zone"], "l'avant")
        self.assertIn("no_damage_on_declared_zone", codes(report))
        self.assertIn("estimate_unavailable", codes(report))
        self.assertNotIn("damage_in_other_zone", codes(report))

        contradiction = next(a for a in report["anomalies"] if a["code"] == "no_damage_on_declared_zone")
        self.assertEqual(contradiction["evidence_ids"], ["ev-form-incident", "ev-image-1", "ev-contract-c-01"])
        self.assertIn("Front impact at low speed.", contradiction["reason"])
        self.assertIn("Pare-chocs avant : aucun dommage notable", contradiction["reason"])
        missing = next(a for a in report["anomalies"] if a["code"] == "estimate_unavailable")
        self.assertEqual(missing["evidence_ids"], ["ev-estimate-status", "ev-contract-c-03"])

        evidence_ids = {e["evidence_id"] for e in result["evidence_store"]["evidences"]}
        for anomaly in report["anomalies"]:
            self.assertTrue(set(anomaly["evidence_ids"]) <= evidence_ids)
        self.assertEqual(result["decision"]["route"], "human_review")
        self.assertIsNone(result["decision"]["fraud_score"])

    def test_claim_002_decision_explains_both_problems(self):
        decision = analyze_claim(DATASET, "CLM-SYN-002")["decision"]
        self.assertEqual(decision["route"], "human_review")
        self.assertEqual(decision["fraud_risk"], "unknown")
        self.assertEqual(decision["clause_ids"], ["C-03", "C-01"])
        self.assertIn("ev-image-1", decision["citations"])
        self.assertIn("aucun devis", decision["explanation"])
        self.assertIn("Pare-chocs avant : aucun dommage notable", decision["explanation"])

    def test_required_unusable_photo_routes_to_review_without_fraud(self):
        self.save_dark_photo()
        decision = self.claim_001(["repair-estimate.txt", "dark.png"])["decision"]
        self.assertEqual((decision["decision"], decision["route"]), ("undetermined", "human_review"))
        self.assertEqual(decision["fraud_score"], 0.1)
        self.assertEqual(decision["fraud_risk"], "low")
        self.assertIn("trop sombre", decision["explanation"])
        self.assertIn("ev-contract-c-03", decision["citations"])

    def test_without_zone_attributes_nothing_is_invented(self):
        result = analyze_claim(DATASET, "CLM-SYN-002")
        for fact in result["evidence_store"]["evidences"]:
            fact["attributes"].pop("description", None)
        report = assess_image_consistency(result["evidence_store"]["evidences"])
        self.assertEqual(report["declared_zone"]["zone"], "indéterminée")
        self.assertEqual(codes(report), ["estimate_unavailable"])

    # --- Official cases that must stay quiet ---------------------------------

    def test_claim_001_side_damage_is_consistent(self):
        result = enrich(analyze_claim(DATASET, "CLM-SYN-001"), DATASET)
        report = assess_image_consistency(result["evidence_store"]["evidences"])
        self.assertEqual(report["status"], "consistent")
        self.assertEqual(report["anomalies"], [])
        self.assertFalse(report["requires_human_review"])

    def test_claim_003_image_matches_estimate(self):
        result = enrich(analyze_claim(DATASET, "CLM-SYN-003"), DATASET)
        report = assess_image_consistency(result["evidence_store"]["evidences"])
        self.assertEqual(report["declared_zone"]["zone"], "indéterminée")
        self.assertEqual(report["status"], "consistent")
        self.assertEqual(report["anomalies"], [])

    # --- Synthetic annotations: other zone vs no damage on the right zone ----

    def test_damage_marked_on_another_zone(self):
        result = self.claim_001(["repair-estimate.txt", "damage-left-side.svg"], "Front impact at low speed.")
        report = assess_image_consistency(result["evidence_store"]["evidences"])
        self.assertEqual(report["status"], "inconsistent")
        self.assertEqual(codes(report), ["damage_in_other_zone"])
        self.assertIn("le côté gauche", report["anomalies"][0]["reason"])

    def test_view_of_another_zone_without_damage_is_not_a_contradiction(self):
        result = self.claim_001(["repair-estimate.txt", "damage-left-side.svg", "damage-rear-view.svg"])
        report = assess_image_consistency(result["evidence_store"]["evidences"])
        self.assertEqual(report["anomalies"], [])
        self.assertEqual(report["status"], "consistent")
        rear = next(o for o in report["observations"] if o["source_ref"].endswith("damage-rear-view.svg"))
        self.assertEqual((rear["zone"], rear["damage"]), ("l'arrière", "aucun dommage notable"))

    # --- Photo quality ---------------------------------------------------------

    def test_required_photo_too_dark_asks_for_a_new_one(self):
        self.save_dark_photo()
        result = self.claim_001(["repair-estimate.txt", "dark.png"])
        report = assess_image_consistency(result["evidence_store"]["evidences"])
        self.assertEqual(report["status"], "insufficient")
        self.assertTrue(report["requires_human_review"])
        self.assertFalse(report["affects_fraud_score"])
        anomaly = report["anomalies"][0]
        self.assertEqual(anomaly["code"], "required_photo_unusable")
        self.assertEqual(anomaly["requested_photo"], "../sample-claim/dark.png")
        self.assertIn("trop sombre", anomaly["reason"])
        self.assertIn("ev-contract-c-03", anomaly["evidence_ids"])
        self.assertEqual(result["decision"]["fraud_score"], 0.1)

    def test_optional_bad_photo_with_sufficient_evidence(self):
        self.save_dark_photo()
        result = self.claim_001(["repair-estimate.txt", "damage-left-side.svg", "dark.png"])
        report = assess_image_consistency(result["evidence_store"]["evidences"])
        self.assertFalse(report["requires_human_review"])
        self.assertEqual(report["status"], "consistent")
        self.assertEqual(codes(report), ["optional_photo_unusable"])
        self.assertEqual(report["anomalies"][0]["severity"], "info")
        self.assertEqual(result["decision"]["decision"], "covered")
        self.assertEqual(result["decision"]["route"], "automatic")

    def test_missing_photo_is_named(self):
        result = self.claim_001(["repair-estimate.txt", "absent.jpg"])
        report = assess_image_consistency(result["evidence_store"]["evidences"])
        anomaly = report["anomalies"][0]
        self.assertEqual(anomaly["code"], "required_photo_unusable")
        self.assertIn("absente", anomaly["reason"])
        self.assertEqual(anomaly["requested_photo"], "../sample-claim/absent.jpg")

    def test_real_photo_only_gives_quality_and_undetermined_zone(self):
        photo = Image.new("RGB", (640, 480), "#707070")
        ImageDraw.Draw(photo).rectangle((50, 50, 480, 400), fill="#c0c0c0")
        photo.save(self.samples / "photo.jpg")
        result = self.claim_001(["repair-estimate.txt", "photo.jpg"])
        report = assess_image_consistency(result["evidence_store"]["evidences"])
        observation = report["observations"][0]
        self.assertEqual(observation["kind"], "real_photo")
        self.assertEqual((observation["zone"], observation["damage"]), ("indéterminée", "indéterminé"))
        self.assertEqual(report["status"], "undetermined")
        self.assertEqual(report["anomalies"], [])

    # --- Zone vocabulary -------------------------------------------------------

    def test_zone_vocabulary(self):
        self.assertEqual(_zone("Front impact at low speed."), {"front"})
        self.assertEqual(_zone("Lateral impact while parking."), {"side"})
        self.assertEqual(_zone("aile avant gauche et portiere avant gauche"), {"left", "front"})
        self.assertEqual(_zone("Pare-chocs arrière enfoncé"), {"rear"})
        self.assertEqual(_zone("Portière droite rayée"), {"right"})
        self.assertEqual(_zone("Major damage after an overnight incident."), set())


if __name__ == "__main__":
    unittest.main()
