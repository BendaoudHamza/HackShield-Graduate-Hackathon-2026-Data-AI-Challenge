"""Repeatable acceptance checks using the supplied synthetic claim fixtures."""

from io import BytesIO
import json
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

import httpx
from PIL import Image

from backend.main import CLAUSES, DATA, SYNTHETIC, app
from backend.providers import PhotoObservation

CLAIMS = json.loads((SYNTHETIC / "claims.json").read_text())
EXPECTED = json.loads((SYNTHETIC / "expected-results.json").read_text())
ESTIMATE = (DATA / "sample-claim/repair-estimate.txt").read_bytes()


class ClaimTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        provider = patch("backend.main.explain_policy", return_value=None)
        provider.start()
        self.addCleanup(provider.stop)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)

    async def upload(self, claim, estimate=None, photo=None):
        files = [("claim_file", ("claim.json", json.dumps(claim), "application/json"))]
        if estimate is not None:
            files.append(("estimate", ("estimate.txt", estimate, "text/plain")))
        if photo is not None:
            files.append(("photos", ("vehicle.png", photo, "image/png")))
        return await self.client.post("/api/claims/analyze", files=files)

    async def test_synthetic_outcomes_and_citations(self):
        for claim, expected in zip(CLAIMS, EXPECTED):
            with self.subTest(claim=claim["claim_id"]):
                estimate = None if expected["fraud_risk"] == "unknown" else ESTIMATE
                response = await self.upload(claim, estimate)
                self.assertEqual(response.status_code, 200)
                result = response.json()["result"]
                self.assertEqual({key: result[key] for key in expected}, expected)
                self.assertTrue(set(result["required_citations"]) <= CLAUSES.keys())
                store = response.json()["evidence_store"]
                self.assertTrue(set(result["evidence_citations"]) <= {e["evidence_id"] for e in store["evidences"]})
                if result["coverage_decision"] == "covered":
                    self.assertEqual(result["eligible_amount_eur"], 1550)
                if result["route"] == "fraud_review":
                    self.assertEqual(store["fraud"]["score"], 0.8)
                    self.assertTrue(store["fraud"]["signals"])

    async def test_malformed_claim_and_unreadable_files(self):
        self.assertEqual((await self.upload({})).status_code, 422)
        for quote, photo in [(b"Missing total", None), (ESTIMATE, b"Invalid PNG")]:
            response = await self.upload(CLAIMS[0], quote, photo)
            self.assertEqual(response.json()["result"]["route"], "human_review")
            self.assertTrue(response.json()["evidence_store"]["consistency"]["issues"])

    async def test_photo_extraction_and_outage(self):
        image = BytesIO()
        Image.new("RGB", (40, 40)).save(image, format="PNG")
        observation = PhotoObservation(assessment="damage_visible", observation="Left door damage.")
        with patch("backend.main.inspect_photo", return_value=observation):
            result = (await self.upload(CLAIMS[0], ESTIMATE, image.getvalue())).json()
            self.assertEqual(result["result"]["coverage_decision"], "covered")
            self.assertTrue(any(e["source_type"] == "image" for e in result["evidence_store"]["evidences"]))
        with patch("backend.main.inspect_photo", side_effect=httpx.ReadTimeout("Provider timeout")):
            result = (await self.upload(CLAIMS[0], ESTIMATE, image.getvalue())).json()
            self.assertEqual(result["result"]["route"], "human_review")
            self.assertIn("Photo 1 could not be analyzed by Gemini.", result["evidence_store"]["consistency"]["issues"])
