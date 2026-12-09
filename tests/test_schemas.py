import json
import unittest
from pathlib import Path

from pydantic import ValidationError

from src.schemas import EvidenceStore


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
EXPECTED_EVIDENCE_STORE = (
    REPOSITORY_ROOT / "data" / "sample-claim" / "expected-evidence-store.json"
)


class EvidenceStoreSchemaTests(unittest.TestCase):
    def test_validates_sample_expected_evidence_store(self):
        data = json.loads(EXPECTED_EVIDENCE_STORE.read_text(encoding="utf-8"))

        evidence_store = EvidenceStore.model_validate(data)

        self.assertEqual(evidence_store.claim_id, "CLM-DEMO-001")
        self.assertEqual(len(evidence_store.evidences), 6)
        self.assertEqual(evidence_store.fraud.score, 0.12)

    def test_rejects_confidence_outside_zero_to_one(self):
        data = json.loads(EXPECTED_EVIDENCE_STORE.read_text(encoding="utf-8"))
        data["evidences"][0]["confidence"] = 1.1

        with self.assertRaises(ValidationError):
            EvidenceStore.model_validate(data)

    def test_rejects_unknown_evidence_source_type(self):
        data = json.loads(EXPECTED_EVIDENCE_STORE.read_text(encoding="utf-8"))
        data["evidences"][0]["source_type"] = "spreadsheet"

        with self.assertRaises(ValidationError):
            EvidenceStore.model_validate(data)


if __name__ == "__main__":
    unittest.main()
