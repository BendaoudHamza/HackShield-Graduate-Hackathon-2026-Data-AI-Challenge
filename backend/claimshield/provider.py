"""Gemini Developer API discovery and schema-bound LangChain workflows."""

import os
from functools import lru_cache

from google import genai
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel


def select_model(catalog, candidates):
    available = {
        model.name.removeprefix("models/")
        for model in catalog
        if model.name and "generateContent" in (model.supported_actions or ())
    }
    for candidate in candidates:
        if candidate and candidate.removeprefix("models/") in available:
            return candidate.removeprefix("models/")
    raise RuntimeError("No configured Gemini model supports generation in this account")


@lru_cache
def verified_model():
    key = os.getenv("GEMINI_API_KEY")
    primary = os.getenv("GEMINI_MODEL")
    if not key or not primary:
        raise RuntimeError("Set GEMINI_API_KEY and GEMINI_MODEL for live interpretation")
    with genai.Client(api_key=key, vertexai=False, http_options={"timeout": 15000}) as client:
        return select_model(client.models.list(), [primary, os.getenv("GEMINI_FALLBACK_MODEL")])


def structured_workflow(schema: type[BaseModel]):
    chat = ChatGoogleGenerativeAI(
        model=verified_model(), api_key=os.environ["GEMINI_API_KEY"],
        vertexai=False, temperature=0, timeout=30, max_retries=1,
    )
    return chat.with_structured_output(schema, method="json_schema")


if __name__ == "__main__":
    print(verified_model())
