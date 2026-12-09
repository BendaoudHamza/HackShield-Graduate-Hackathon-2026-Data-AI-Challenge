import tempfile
import unittest
from pathlib import Path

from src.llm.text_provider import (
    ALLOWED_MODELS as ALLOWED_TEXT_MODELS,
    DEFAULT_MODEL as DEFAULT_TEXT_MODEL,
    TextAnalyzer,
)
from src.llm.visual_provider import (
    ALLOWED_MODELS as ALLOWED_IMAGE_MODELS,
    DEFAULT_MODEL as DEFAULT_IMAGE_MODEL,
    ImageAnalyzer,
)


class TextAnalyzerTests(unittest.TestCase):
    def test_requires_api_key(self):
        with self.assertRaisesRegex(ValueError, "Groq API key is required"):
            TextAnalyzer(api_key="")

    def test_rejects_model_not_in_allowed_models(self):
        with self.assertRaisesRegex(ValueError, "Unsupported text model"):
            TextAnalyzer(api_key="test-key", model="not-a-model")

    def test_creates_with_default_model_and_api_key(self):
        analyzer = TextAnalyzer(api_key="test-key")

        self.assertEqual(analyzer.model, DEFAULT_TEXT_MODEL)
        self.assertIn(analyzer.model, ALLOWED_TEXT_MODELS)

    def test_rejects_empty_text(self):
        analyzer = TextAnalyzer(api_key="test-key")

        with self.assertRaisesRegex(ValueError, "non-empty"):
            analyzer.analyze(" ")


class ImageAnalyzerTests(unittest.TestCase):
    def test_requires_api_key(self):
        with self.assertRaisesRegex(ValueError, "Gemini API key is required"):
            ImageAnalyzer(api_key="")

    def test_rejects_model_not_in_allowed_models(self):
        with self.assertRaisesRegex(ValueError, "Unsupported image model"):
            ImageAnalyzer(api_key="test-key", model="not-a-model")

    def test_creates_with_default_model_and_api_key(self):
        analyzer = ImageAnalyzer(api_key="test-key")

        self.assertEqual(analyzer.model, DEFAULT_IMAGE_MODEL)
        self.assertIn(analyzer.model, ALLOWED_IMAGE_MODELS)

    def test_rejects_missing_image_file(self):
        analyzer = ImageAnalyzer(api_key="test-key")

        with self.assertRaises(FileNotFoundError):
            analyzer.analyze("missing-image.png")

    def test_rejects_svg_images(self):
        analyzer = ImageAnalyzer(api_key="test-key")

        with tempfile.TemporaryDirectory() as directory:
            svg_path = Path(directory) / "damage.svg"
            svg_path.write_text("<svg></svg>", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "Unsupported image type"):
                analyzer.analyze(svg_path)


if __name__ == "__main__":
    unittest.main()
