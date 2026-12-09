import unittest

from pydantic import ValidationError

from src.llm.common import parse_evidence_candidates
from src.orchestrator import enrich_evidence_candidates


VALID_RESPONSE = """
[
  {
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

    def test_rejects_source_type_from_model_output(self):
        response = VALID_RESPONSE.replace(
            '"source_ref":',
            '"source_type": "pdf", "source_ref":',
        )

        with self.assertRaises(ValidationError):
            parse_evidence_candidates(response)

    def test_rejects_confidence_outside_zero_to_one(self):
        response = VALID_RESPONSE.replace('"confidence": 0.98', '"confidence": 2')

        with self.assertRaises(ValidationError):
            parse_evidence_candidates(response)

    def test_orchestrator_adds_type_and_id_to_candidate(self):
        candidate = parse_evidence_candidates(VALID_RESPONSE)[0]

        evidence = enrich_evidence_candidates(
            [candidate],
            source_type="pdf",
            source_ref="repair-estimate.txt",
        )[0]

        self.assertEqual(evidence.source_type, "pdf")
        self.assertRegex(evidence.evidence_id, r"^ev-pdf-[a-f0-9]+$")
        self.assertEqual(evidence.source_ref, candidate.source_ref)

    def test_orchestrator_rejects_unrelated_source_reference(self):
        candidate = parse_evidence_candidates(VALID_RESPONSE)[0]

        with self.assertRaisesRegex(ValueError, "does not match"):
            enrich_evidence_candidates(
                [candidate],
                source_type="pdf",
                source_ref="another-document.txt",
            )


if __name__ == "__main__":
    unittest.main()
