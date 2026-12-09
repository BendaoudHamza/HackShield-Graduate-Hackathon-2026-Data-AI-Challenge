"""Degraded inputs: each perturbation must keep a usable, explained state."""

import unittest

from tools.evaluate_claims import PERTURBATIONS, check, run_perturbation


class PerturbationTests(unittest.TestCase):
    def test_perturbations_follow_the_contract(self):
        for case in PERTURBATIONS:
            with self.subTest(case=case["name"]):
                result = run_perturbation(case)
                checks = check(result, case["expected"])
                self.assertTrue(all(checks.values()), f'{case["name"]}: {checks} -> {result["decision"]}')
                self.assertTrue(result["decision"]["explanation"])

    def test_unreadable_image_is_reported_not_hidden(self):
        case = next(c for c in PERTURBATIONS if c["name"] == "image-illisible")
        result = run_perturbation(case)
        image = next(e for e in result["evidence_store"]["evidences"] if e["evidence_id"] == "ev-image-1")
        self.assertEqual(image["attributes"]["status"], "unreadable")
        self.assertEqual(image["source_ref"], "../sample-claim/damage-left-side.svg")


if __name__ == "__main__":
    unittest.main()
