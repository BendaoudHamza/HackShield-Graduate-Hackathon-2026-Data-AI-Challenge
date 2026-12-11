import json
from typing import TypeVar

import httpx
from pydantic import BaseModel

from app.core.config import Settings
from app.core.logging import logger

ResponseModel = TypeVar("ResponseModel", bound=BaseModel)


def request_groq_json(
    settings: Settings, schema_name: str, schema: type[ResponseModel],
    instructions: str, context: dict,
) -> ResponseModel | None:
    try:
        response = httpx.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {settings.groq_api_key.get_secret_value().strip()}"},
            timeout=settings.http_timeout,
            json={
                "model": settings.groq_model,
                "messages": [
                    {"role": "system", "content": instructions},
                    {"role": "user", "content": json.dumps(context, ensure_ascii=False)},
                ],
                "reasoning_effort": "low",
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {
                        "name": schema_name,
                        "strict": True,
                        "schema": schema.model_json_schema(),
                    },
                },
            },
        )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        return schema.model_validate_json(content)
    except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError) as exc:
        logger.warning("Groq %s unavailable (%s)", schema_name, type(exc).__name__)
        return None
