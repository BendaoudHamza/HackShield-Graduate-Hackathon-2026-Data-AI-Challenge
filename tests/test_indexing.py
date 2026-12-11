import unittest

from src.indexing import load_policy_documents, load_policy_index


class PolicyIndexTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.documents = load_policy_documents()
        cls.index = load_policy_index()

    def test_loads_policy_records_and_individual_clauses(self):
        policy_records = [
            document
            for document in self.documents
            if document.source_type == "policy_record"
        ]
        clauses = [
            document
            for document in self.documents
            if document.source_type == "contract_clause"
        ]

        self.assertEqual(len(policy_records), 4)
        self.assertEqual(len(clauses), 5)

    def test_string_query_ranks_relevant_contract_clause(self):
        results = self.index.retrieve("mechanical failure exclusion", top_k=1)

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["metadata"]["source_id"], "C-02")
        self.assertEqual(
            results[0]["metadata"]["source_type"], "contract_clause"
        )
        self.assertIn("excluded", results[0]["content"])

    def test_dictionary_query_ranks_matching_policy_record(self):
        results = self.index.retrieve(
            {
                "policy_id": "POL-SYN-AUTO-001",
                "coverage": ["collision_damage"],
                "deductible_eur": 300,
            },
            top_k=1,
        )

        self.assertEqual(
            results[0]["metadata"]["source_id"], "POL-SYN-AUTO-001"
        )
        self.assertEqual(
            results[0]["metadata"]["source_type"], "policy_record"
        )
        self.assertIn(
            "data/synthetic-dataset/policies.json",
            results[0]["metadata"]["source_path"],
        )

    def test_returns_no_results_when_query_has_no_matching_terms(self):
        results = self.index.retrieve("quasar unicycle", top_k=3)

        self.assertEqual(results, [])

    def test_rejects_non_positive_top_k(self):
        with self.assertRaisesRegex(ValueError, "at least 1"):
            self.index.retrieve("collision", top_k=0)


if __name__ == "__main__":
    unittest.main()
