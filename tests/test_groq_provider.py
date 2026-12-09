import unittest

from src.llm.provider import ALLOWED_MODELS, DEFAULT_MODEL, GroqProvider


class GroqProviderTests(unittest.TestCase):
    def test_requires_api_key(self):
        with self.assertRaisesRegex(ValueError, "API key is required"):
            GroqProvider(api_key="")

    def test_rejects_model_not_in_allowed_models(self):
        with self.assertRaisesRegex(ValueError, "Unsupported Groq model"):
            GroqProvider(api_key="test-key", model="random-model-name")

    def test_creates_provider_with_allowed_model_and_api_key(self):
        provider = GroqProvider(api_key="test-key", model=DEFAULT_MODEL)

        self.assertEqual(provider.model, DEFAULT_MODEL)
        self.assertIn(provider.model, ALLOWED_MODELS)
        self.assertIsNotNone(provider.client)


if __name__ == "__main__":
    unittest.main()
