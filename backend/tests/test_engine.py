import copy
import json
from io import BytesIO
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

import httpx
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from backend.app.main import app
from backend.app.policy_repository import DATA, ROOT, SYNTHETIC

CLAIMS = json.loads((SYNTHETIC / "claims.json").read_text())
STANDARD = (DATA / "sample-claim/repair-estimate.txt").read_bytes()
WINDSHIELD = (ROOT / "demo/windshield-estimate.txt").read_bytes()


class EngineTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)
        env = patch.dict("os.environ", {"VERICLAIM_OLLAMA_MODEL": ""})
        env.start()
        self.addCleanup(env.stop)

    async def submit(self, claim=None, contents=STANDARD, filename="quote.txt", extra=False):
        fields = [("claim", (None, json.dumps(CLAIMS[0] if claim is None else claim)))]
        if contents is not None:
            fields.append(("files", (filename, contents)))
        if extra:
            fields.append(("files", ("second.txt", STANDARD)))
        return await self.client.post("/api/v1/claims/analyze", files=fields)

    async def test_official_cases(self):
        expected = [
            ("COVERED", "automatic", 1550, 0, ["C-01", "C-05"]),
            ("HUMAN_REVIEW", "human_review", None, None, ["C-03"]),
            ("HUMAN_REVIEW", "fraud_review", None, 1, ["C-01", "C-04"]),
            ("NOT_COVERED", "automatic", None, 0, ["C-02"]),
        ]
        for index, (claim, target) in enumerate(zip(CLAIMS, expected)):
            with self.subTest(claim=claim["claim_id"]):
                response = await self.submit(claim, None if index == 1 else STANDARD)
                self.assertEqual(response.status_code, 200)
                payload = response.json()
                self.assertEqual(tuple(payload[key] for key in (
                    "decision", "route", "eligible_amount_eur", "fraud_risk_score"
                )) + ([clause["clause_id"] for clause in payload["matched_clauses"]],), target)
                ids = {item["evidence_id"] for item in payload["evidence_store"]["evidences"]}
                self.assertLessEqual(set(payload["citations"]), ids)
                if index == 2:
                    self.assertEqual({item["code"] for item in payload["fraud_signals"]},
                                     {"amount_mismatch", "estimate_predates_incident"})

    async def test_quote_changes_same_claim(self):
        payload = (await self.submit(contents=WINDSHIELD)).json()
        self.assertEqual(payload["route"], "human_review")
        self.assertIn("repair_area_mismatch", {issue["code"] for issue in payload["issues"]})
        self.assertTrue(any("windshield only" in item["claim"] for item in payload["evidence_store"]["evidences"]))
        self.assertIn("ev-estimate-repair-area", payload["citations"])

    async def test_missing_blank_and_ambiguous(self):
        for quote, code in [(None, "estimate_missing"), (b"", "estimate_unreadable"),
                            (STANDARD + b"\nGrand total: 2000 EUR", "total_ambiguous")]:
            with self.subTest(code=code):
                outcome = (await self.submit(contents=quote)).json()
                self.assertEqual(outcome["route"], "human_review")
                self.assertIsNone(outcome["fraud_risk_score"])
                self.assertIn(code, {issue["code"] for issue in outcome["issues"]})

    async def test_unknown_expired_and_invalid(self):
        unknown = dict(CLAIMS[0], policy_id="unknown")
        self.assertEqual((await self.submit(unknown)).json()["route"], "human_review")
        expired = copy.deepcopy(CLAIMS[0])
        expired["incident"]["date"] = "2027-01-01"
        self.assertEqual((await self.submit(expired)).json()["decision"], "NOT_COVERED")
        for date in ("2026-02-29", "18/11/2026"):
            expired["incident"]["date"] = date
            self.assertEqual((await self.submit(expired)).status_code, 422)
        self.assertEqual((await self.submit(dict(CLAIMS[0], estimated_amount_eur=True))).status_code, 422)

    async def test_text_pdf_and_locale(self):
        writer = PdfWriter()
        page = writer.add_blank_page(width=595, height=842)
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): DictionaryObject({
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
                NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
            })})
        })
        contents = DecodedStreamObject()
        contents.set_data(
            b"BT /F1 14 Tf 60 760 Td (Montant total TTC: 1 850,50 \200) Tj "
            b"0 -25 Td (Date du devis: 18/11/2026) Tj ET"
        )
        page.replace_contents(contents)
        output = BytesIO()
        writer.write(output)
        result = (await self.submit(contents=output.getvalue(), filename="quote.pdf")).json()
        self.assertEqual(result["eligible_amount_eur"], 1550.50)
        self.assertTrue(any(item["source_ref"] == "quote.pdf#page=1&line=1"
                            for item in result["evidence_store"]["evidences"]))

    async def test_bad_uploads(self):
        self.assertEqual((await self.submit(filename="photo.png")).status_code, 415)
        self.assertEqual((await self.submit(extra=True)).status_code, 422)

    async def test_form_denial_and_maintenance(self):
        claim = copy.deepcopy(CLAIMS[0])
        claim["incident"]["description"] = "No collision occurred."
        self.assertEqual((await self.submit(claim)).json()["route"], "human_review")
        result = (await self.submit(contents=STANDARD + b"\nRoutine maintenance")).json()
        self.assertEqual(result["route"], "human_review")
        self.assertIn("ev-estimate-collision-context", result["citations"])

    async def test_model_must_verify_exact_total(self):
        for quote, proposal in [
            (b"Customer payable | 1850 EUR", "3000 EUR"),
            (b"Subtotal | 1850 EUR", "1850 EUR"),
            (b"Customer payable | -1850 EUR", "1850 EUR"),
            (b"Customer payable | 1 850 EUR", "850 EUR"),
        ]:
            with self.subTest(quote=quote), patch("backend.app.llm.ask", return_value={
                "total": {"line": 1, "value": proposal}
            }):
                result = (await self.submit(contents=quote)).json()
                self.assertNotIn("ev-estimate-total", {item["evidence_id"] for item in result["evidence_store"]["evidences"]})
        with patch("backend.app.llm.ask", return_value={
            "total": {"line": 1, "value": "1850 EUR"},
            "issue_date": {"line": 2, "value": "2026-11-18"},
        }):
            result = (await self.submit(contents=b"Customer payable | 1850 EUR\nPrepared | 2026-11-18")).json()
            self.assertEqual(result["route"], "human_review")
            self.assertIn("llm_estimate_needs_verification", {issue["code"] for issue in result["issues"]})

    async def test_unrelated_policy_quote_and_timeout(self):
        with patch("backend.app.policy_rag.ask", return_value={"evidence_id": "ev-contract-c-02", "quote": "Invalid"}):
            result = (await self.submit()).json()
            self.assertNotIn("generated_explanation", result)
        with patch.dict("os.environ", {"VERICLAIM_OLLAMA_MODEL": "qwen2.5:1.5b"}), patch(
            "backend.app.llm.urlopen", side_effect=TimeoutError
        ):
            result = (await self.submit()).json()
            self.assertEqual(result["decision"], "COVERED")
            self.assertNotIn("generated_explanation", result)
