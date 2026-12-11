import unittest

from pydantic import ValidationError

from src.llm.common import parse_evidence_candidates
from src.orchestrator import validate_evidence_candidates


VALID_RESPONSE = """
[
  {
    "evidence_id": "ev-pdf-estimate-total",
    "source_type": "pdf",
    "source_ref": "repair-estimate.txt#Montant total TTC",
    "claim": "The estimate total is 1850 EUR.",
    "confidence": 0.98,
    "attributes": {"amount_eur": 1850}
  }
]
"""


class EvidenceCandidateTests(unittest.TestCase):
    def test_parses_a_json_array_of_evidence_candidates(self):
        candidates = parse_evidence_candidates(VALID_RESPONSE)

        self.assertEqual(len(candidates), 1)
        self.assertEqual(
            candidates[0].source_ref,
            "repair-estimate.txt#Montant total TTC",
        )
        self.assertEqual(candidates[0].attributes["amount_eur"], 1850)

    def test_parses_an_empty_evidence_array(self):
        self.assertEqual(parse_evidence_candidates("[]"), [])

    def test_rejects_an_object_instead_of_a_json_array(self):
        with self.assertRaisesRegex(ValueError, "JSON array"):
            parse_evidence_candidates('{"evidences": []}')

    def test_rejects_malformed_json(self):
        with self.assertRaisesRegex(ValueError, "valid JSON"):
            parse_evidence_candidates("[")

    def test_parses_analyzer_provided_source_type_and_evidence_id(self):
        candidate = parse_evidence_candidates(VALID_RESPONSE)[0]

        self.assertEqual(candidate.source_type, "pdf")
        self.assertEqual(candidate.evidence_id, "ev-pdf-estimate-total")

    def test_rejects_confidence_outside_zero_to_one(self):
        response = VALID_RESPONSE.replace('"confidence": 0.98', '"confidence": 2')

        with self.assertRaises(ValidationError):
            parse_evidence_candidates(response)

    def test_orchestrator_validates_and_preserves_type_and_id(self):
        candidate = parse_evidence_candidates(VALID_RESPONSE)[0]

        evidence = validate_evidence_candidates(
            [candidate],
            source_type="pdf",
            source_ref="repair-estimate.txt",
        )[0]

        self.assertEqual(evidence.source_type, "pdf")
        self.assertEqual(evidence.evidence_id, "ev-pdf-estimate-total")
        self.assertEqual(evidence.source_ref, candidate.source_ref)

    def test_orchestrator_rejects_mismatched_source_type(self):
        candidate = parse_evidence_candidates(VALID_RESPONSE)[0]

        with self.assertRaisesRegex(ValueError, "does not match"):
            validate_evidence_candidates(
                [candidate],
                source_type="image",
                source_ref="repair-estimate.txt",
            )

    def test_orchestrator_rejects_duplicate_evidence_ids(self):
        candidate = parse_evidence_candidates(VALID_RESPONSE)[0]

        with self.assertRaisesRegex(ValueError, "Duplicate evidence ID"):
            validate_evidence_candidates(
                [candidate, candidate],
                source_type="pdf",
                source_ref="repair-estimate.txt",
            )

    def test_orchestrator_rejects_unrelated_source_reference(self):
        candidate = parse_evidence_candidates(VALID_RESPONSE)[0]

        with self.assertRaisesRegex(ValueError, "does not match"):
            validate_evidence_candidates(
                [candidate],
                source_type="pdf",
                source_ref="another-document.txt",
            )


if __name__ == "__main__":
    unittest.main()
