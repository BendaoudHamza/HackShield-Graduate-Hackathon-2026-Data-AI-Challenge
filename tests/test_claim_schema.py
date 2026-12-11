import json
import unittest
from pathlib import Path

from pydantic import ValidationError

from src.schemas import Claim


SAMPLE_CLAIM = (
    Path(__file__).resolve().parents[1]
    / "data"
    / "sample-claim"
    / "claim.json"
)


class ClaimSchemaTests(unittest.TestCase):
    def test_validates_sample_claim(self):
        claim_data = json.loads(SAMPLE_CLAIM.read_text(encoding="utf-8"))

        claim = Claim.model_validate(claim_data)

        self.assertEqual(claim.claim_id, "CLM-DEMO-001")
        self.assertEqual(claim.incident.estimated_amount_eur, 1850)
        self.assertEqual(len(claim.attachments), 4)

    def test_rejects_claim_without_policy(self):
        claim_data = json.loads(SAMPLE_CLAIM.read_text(encoding="utf-8"))
        del claim_data["policy"]

        with self.assertRaises(ValidationError):
            Claim.model_validate(claim_data)


if __name__ == "__main__":
    unittest.main()
