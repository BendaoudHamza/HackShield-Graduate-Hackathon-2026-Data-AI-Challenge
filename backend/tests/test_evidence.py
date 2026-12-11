"""Exercise extraction-only records, parsing provenance, and citation validation."""

import unittest
from pathlib import Path
from unittest.mock import patch

from backend.claim_reader import ClaimCase, EvidenceFile
from backend.evidence import extract_case_evidence, official_evidence_store
from backend.estimate import SourceLine, _join_paddle_fragments


class EvidenceTest(unittest.TestCase):
    def case(self, amount=1850, *, estimate=True, extra=()):
        manifest = {
            "claim_id": "CLM-EVIDENCE-TEST",
            "claim_uuid": "67170c56-7af2-4ae2-9ef4-abd3f6cbbace",
            "incident": {"date": "2026-11-17", "type": "collision", "description": "Side impact"},
            "estimated_amount_eur": amount,
            "currency": "EUR", "policy_id": "POL-1",
            "policy": {"policy_id": "POL-1", "coverage": ["collision_damage"],
                       "effective_from": "2026-01-01", "effective_to": "2026-12-31", "deductible_eur": 300},
        }
        sample = Path("data/sample-claim/repair-estimate.txt").read_bytes()
        source = self.attachment("cf4dc329-22c2-40bb-b16f-d4a8e17a59df", "repair_estimate",
                                 "repair-estimate.txt", "text/plain", sample)
        contract = EvidenceFile(
            {"contract_ref": "catalog/auto-policy.md", "mime_type": "text/markdown"},
            Path("data/synthetic-dataset/contracts/auto-policy-synthetic.md").read_bytes(), True,
        )
        return ClaimCase(manifest, ((source,) if estimate else ()) + extra, contract)

    def attachment(self, identifier, category, name, mime, content):
        return EvidenceFile({
            "attachment_id": identifier, "filename": name, "category": category, "mime_type": mime,
        }, content, True)

    def test_form_estimate_and_catalog_are_independent_sources(self):
        run = extract_case_evidence(self.case(2000))
        observations = {item["field"]: item for item in run["evidence"] if item["field"] != "policy_clause"}
        declared, repair = observations["declared_amount"], observations["repair_estimate_total"]
        self.assertEqual(declared["value"], {"amount": 2000, "currency": "EUR"})
        self.assertEqual(repair["value"], {"amount": 1850, "currency": "EUR"})
        self.assertEqual(declared["location"], {"json_pointer": "/estimated_amount_eur"})
        self.assertEqual(repair["location"], {"line": 5})
        self.assertIn("1850 EUR", repair["original_text"])
        self.assertIsNone(repair["confidence"])
        self.assertEqual(observations["repair_estimate_date"]["value"], "2026-11-18")
        self.assertEqual(observations["repair_estimate_reference"]["value"], "DEV-001")
        self.assertEqual(observations["policy_effective_from"]["value"], "2026-01-01")
        self.assertEqual(observations["policy_deductible_eur"]["value"], {"amount": 300, "currency": "EUR"})
        clauses = [item for item in run["evidence"] if item["field"] == "policy_clause"]
        self.assertEqual([item["value"]["clause_id"] for item in clauses], [f"C-0{i}" for i in range(1, 6)])
        self.assertEqual(run["evidence_links"], [])
        self.assertTrue(all(item["kind"] == "observation" for item in run["evidence"]))
        exported = official_evidence_store(run)
        self.assertEqual(exported["consistency"], {"status": "pending"})
        self.assertEqual(exported["fraud"], {"status": "pending"})

    def test_report_and_uploaded_policy_are_distinct_and_car_photo_is_not_read(self):
        report = self.attachment("cbf55f94-9240-4720-84fa-d1055166f037", "accident_declaration",
                                 "constat.txt", "text/plain",
                                 "Date de l'accident : 17/11/2026\nLieu : Parking A\n"
                                 "Montant déclaré : 1 850,00 EUR\nNuméro de police : POL-1".encode())
        policy = self.attachment("8f09e7d1-7a66-4193-9ea4-1f80146525db", "policy_document",
                                 "police.json", "application/json",
                                 b'{"policy_id":"POL-document","effective_from":"2026-01-02","coverage":["collision_damage"]}')
        car = self.attachment("35b99508-d007-489f-9d2f-1b4a2cbdf557", "vehicle_photo", "car.png", "image/png", b"unused")
        run = extract_case_evidence(self.case(extra=(report, policy, car)))
        observations = {item["field"]: item for item in run["evidence"]}
        self.assertEqual(observations["reported_accident_date"]["value"], "2026-11-17")
        self.assertEqual(observations["reported_accident_location"]["location"], {"line": 2})
        self.assertEqual(observations["reported_claim_amount"]["value"], {"amount": 1850, "currency": "EUR"})
        self.assertEqual(observations["reported_policy_id"]["value"], "POL-1")
        self.assertEqual(run["document_routes"][-1]["status"], "vision_pending")
        self.assertEqual(observations["document_policy_id"]["value"], "POL-document")
        self.assertEqual(observations["policy_id"]["value"], "POL-1")
        self.assertNotIn(car.metadata["attachment_id"], {item["attachment_id"] for item in run["evidence"]})

    def test_missing_or_unreadable_estimate_preserves_uncertainty(self):
        missing = extract_case_evidence(self.case(estimate=False))
        self.assertIn("repair_estimate_missing", [issue["code"] for issue in missing["issues"]])
        with patch("backend.evidence.read_document_lines", side_effect=RuntimeError("OCR error")):
            failed = extract_case_evidence(self.case())
        self.assertEqual(failed["issues"][0]["code"], "document_extraction_failed")
        self.assertTrue(failed["issues"][0]["attachment_id"])
        self.assertFalse(any(item["field"] == "repair_estimate_total" for item in failed["evidence"]))

    def test_citations_to_nonexistent_evidence_are_rejected(self):
        run = extract_case_evidence(self.case())
        run["evidence_links"].append({
            "finding_evidence_id": "ev-missing-finding",
            "supporting_evidence_id": "ev-claim-incident-date",
        })
        with self.assertRaisesRegex(ValueError, "Invalid evidence citation"):
            official_evidence_store(run)

    def test_overlapping_ocr_fragments_preserve_complete_coverage_phrase(self):
        fragments = [
            SourceLine("Garanties : Dommages", {"ocr_line": 5, "bbox": [0.034, 0.621, 0.367, 0.096]}, "paddleocr", 0.98),
            SourceLine("s collision", {"ocr_line": 6, "bbox": [0.379, 0.627, 0.146, 0.088]}, "paddleocr", 0.97),
        ]
        [line] = _join_paddle_fragments(fragments, 1000, 480)
        self.assertEqual(line.text, "Garanties : Dommages collision")
        self.assertEqual(line.location["ocr_lines"], [5, 6])
        self.assertEqual(line.confidence, 0.97)
