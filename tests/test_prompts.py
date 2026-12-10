import unittest

from src.prompts import (
    get_image_modality_sys_prompt,
    get_text_modality_sys_prompt,
)


class AnalyzerPromptTests(unittest.TestCase):
    def test_text_prompt_includes_estimate_attribute_guidance(self):
        prompt = get_text_modality_sys_prompt()

        self.assertIn('"amount_eur"', prompt)
        self.assertIn('"incident_date"', prompt)
        self.assertIn('"zone"', prompt)
        self.assertIn("Do not invent other keys.", prompt)

    def test_image_prompt_includes_visual_attribute_guidance(self):
        prompt = get_image_modality_sys_prompt()

        self.assertIn('"zone"', prompt)
        self.assertIn('"severity"', prompt)
        self.assertIn("moderate", prompt)


if __name__ == "__main__":
    unittest.main()
