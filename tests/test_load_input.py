import json
import tempfile
import unittest
from pathlib import Path

from src.scripts.read_claim_inputs import load_claim_inputs


class LoadClaimInputsTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.claim_dir = Path(self.temp_dir.name)
        self.manifest_path = self.claim_dir / "claim.json"

    def tearDown(self):
        self.temp_dir.cleanup()

    def write_manifest(self, content):
        self.manifest_path.write_text(content, encoding="utf-8")

    def test_reads_manifest_and_attachment_bytes(self):
        attachment_path = self.claim_dir / "damage.svg"
        attachment_path.write_bytes(b"<svg>demo</svg>")
        self.write_manifest(
            json.dumps(
                {
                    "claim_id": "CLM-TEST",
                    "attachments": [{"type": "image", "path": "damage.svg"}],
                }
            )
        )

        claim, attachments = load_claim_inputs(self.manifest_path)

        self.assertEqual(claim["claim_id"], "CLM-TEST")
        self.assertEqual(len(attachments), 1)
        attachment, path, content = attachments[0]
        self.assertEqual(attachment["type"], "image")
        self.assertEqual(path, attachment_path.resolve())
        self.assertEqual(content, b"<svg>demo</svg>")

    def test_rejects_malformed_json(self):
        self.write_manifest("{")

        with self.assertRaises(json.JSONDecodeError):
            load_claim_inputs(self.manifest_path)

    def test_rejects_non_object_manifest(self):
        self.write_manifest("[]")

        with self.assertRaisesRegex(ValueError, "JSON object"):
            load_claim_inputs(self.manifest_path)

    def test_rejects_missing_or_invalid_required_fields(self):
        invalid_claims = (
            {"attachments": []},
            {"claim_id": "", "attachments": []},
            {"claim_id": "CLM-TEST", "attachments": {}},
        )
        for claim in invalid_claims:
            with self.subTest(claim=claim):
                self.write_manifest(json.dumps(claim))
                with self.assertRaises(ValueError):
                    load_claim_inputs(self.manifest_path)

    def test_rejects_malformed_attachment_entry(self):
        self.write_manifest(
            json.dumps({"claim_id": "CLM-TEST", "attachments": ["damage.svg"]})
        )

        with self.assertRaisesRegex(ValueError, "must be a JSON object"):
            load_claim_inputs(self.manifest_path)

    def test_rejects_attachment_path_outside_claim_directory(self):
        self.write_manifest(
            json.dumps(
                {
                    "claim_id": "CLM-TEST",
                    "attachments": [{"type": "image", "path": "../outside.svg"}],
                }
            )
        )

        with self.assertRaisesRegex(ValueError, "escapes the claim directory"):
            load_claim_inputs(self.manifest_path)

    def test_fails_when_attachment_is_missing(self):
        self.write_manifest(
            json.dumps(
                {
                    "claim_id": "CLM-TEST",
                    "attachments": [{"type": "image", "path": "missing.svg"}],
                }
            )
        )

        with self.assertRaises(FileNotFoundError):
            load_claim_inputs(self.manifest_path)


if __name__ == "__main__":
    unittest.main()