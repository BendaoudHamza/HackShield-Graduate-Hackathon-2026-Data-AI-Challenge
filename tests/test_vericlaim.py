"""Regression tests for the four supplied claims and degraded inputs."""

import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from vericlaim.decision import decide, validate_citations
from vericlaim.pipeline import analyze_claim


DATA = Path(__file__).resolve().parent.parent / "data"
DATASET = DATA / "synthetic-dataset"


class VeriClaimTests(unittest.TestCase):
    def test_supplied_routing_and_clauses(self):
        labels = json.loads((DATASET / "expected-results.json").read_text(encoding="utf-8"))
        for label in labels:
            claim_id = label["claim_id"]
            with self.subTest(claim=claim_id):
                result = analyze_claim(DATASET, claim_id)
                decision = result["decision"]
                self.assertEqual(decision["decision"], label["coverage_decision"])
                self.assertEqual(decision["route"], label["route"])
                self.assertEqual(decision["fraud_risk"], label["fraud_risk"])
                self.assertTrue(set(label["required_citations"]) <= set(decision["clause_ids"]))
                evidences = result["evidence_store"]["evidences"]
                self.assertTrue(set(decision["citations"]) <= {item["evidence_id"] for item in evidences})

    def test_deductible_and_adjudication_without_source_files(self):
        with TemporaryDirectory() as directory:
            data = Path(directory) / "data"
            shutil.copytree(DATA, data)
            result = analyze_claim(data / DATASET.name, "CLM-SYN-001")
            shutil.rmtree(data)
            decision = decide(result["evidence_store"])
        self.assertEqual(decision, result["decision"])
        self.assertEqual(decision["eligible_amount_eur"], 1550)

    def test_unreadable_devis_goes_to_review(self):
        with TemporaryDirectory() as directory:
            data = Path(directory) / "data"
            shutil.copytree(DATA, data)
            estimate = data / "sample-claim" / "repair-estimate.txt"
            estimate.write_bytes(b"\xff\xfe\xfd")
            result = analyze_claim(data / DATASET.name, "CLM-SYN-001")
        self.assertEqual(result["decision"]["route"], "human_review")
        self.assertIn("C-03", result["decision"]["clause_ids"])
        self.assertIn("illisible", result["decision"]["explanation"])

    def test_missing_citation_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "citation_invalid"):
            validate_citations(["ev-inexistent"], {})
