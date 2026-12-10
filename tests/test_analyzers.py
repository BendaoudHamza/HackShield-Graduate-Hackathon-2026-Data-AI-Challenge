import base64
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
    image_to_data_url,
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
            analyzer.analyze(" ", source_type="pdf")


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
            analyzer.analyze("missing-image.png", source_type="image")

    def test_converts_svg_images_to_png_data_urls(self):
        with tempfile.TemporaryDirectory() as directory:
            svg_path = Path(directory) / "damage.svg"
            svg_path.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1">'
                '<rect width="1" height="1" fill="#ff0000"/></svg>',
                encoding="utf-8",
            )

            data_url = image_to_data_url(svg_path)

        self.assertTrue(data_url.startswith("data:image/png;base64,"))
        encoded_image = data_url.split(",", maxsplit=1)[1]
        self.assertEqual(base64.b64decode(encoded_image)[:8], b"\x89PNG\r\n\x1a\n")


if __name__ == "__main__":
    unittest.main()
