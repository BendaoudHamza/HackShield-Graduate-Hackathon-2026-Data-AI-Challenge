"""The decision letter must follow the decision and never accuse."""

import copy
from pathlib import Path
import unittest

from vericlaim.letter import HEADER, draft_letter
from vericlaim.pipeline import analyze_claim


DATASET = Path(__file__).resolve().parent.parent / "data" / "synthetic-dataset"


def body(letter):
    return letter.split("---")[0]


class LetterTests(unittest.TestCase):
    def test_covered_letter_states_amount_and_clauses(self):
        letter = draft_letter(analyze_claim(DATASET, "CLM-SYN-001"))
        self.assertTrue(letter.startswith(HEADER))
        self.assertIn("CLM-SYN-001", letter)
        self.assertIn("1 550 EUR", body(letter))
        self.assertIn("300 EUR", body(letter))
        self.assertIn("clause C-01", body(letter))
        self.assertIn("clause C-05", body(letter))

    def test_refusal_cites_the_exclusion(self):
        letter = draft_letter(analyze_claim(DATASET, "CLM-SYN-004"))
        self.assertIn("pas en mesure de prendre en charge", body(letter))
        self.assertIn("clause C-02", body(letter))

    def test_missing_piece_asks_for_documents(self):
        letter = draft_letter(analyze_claim(DATASET, "CLM-SYN-002"))
        self.assertIn("gestionnaire", body(letter))
        self.assertIn("pièces manquantes", body(letter))

    def test_fraud_review_does_not_accuse(self):
        letter = body(draft_letter(analyze_claim(DATASET, "CLM-SYN-003"))).lower()
        self.assertIn("vérifications complémentaires", letter)
        for word in ("fraude", "frauduleu", "suspect", "mensonge"):
            self.assertNotIn(word, letter)

    def test_every_cited_evidence_is_in_the_annex(self):
        result = analyze_claim(DATASET, "CLM-SYN-003")
        annex = draft_letter(result).split("---")[1]
        for identifier in result["decision"]["citations"]:
            self.assertIn(identifier, annex)

    def test_invented_citation_blocks_the_letter(self):
        result = copy.deepcopy(analyze_claim(DATASET, "CLM-SYN-001"))
        result["decision"]["citations"].append("ev-invented")
        with self.assertRaisesRegex(ValueError, "citation_invalid"):
            draft_letter(result)


if __name__ == "__main__":
    unittest.main()
