"""One-request, low-cost verification of auth and Structured Outputs."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys

from pydantic import BaseModel, ConfigDict, Field

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.providers.openai import OpenAIProvider, OpenAISettings, OpenAITask
from backend.rag.contract import parse_contract
from backend.rag.hybrid import search_clauses_hybrid


class SmokeOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str = Field(pattern="^ok$")


async def main() -> None:
    settings = OpenAISettings()
    provider = OpenAIProvider(settings)
    try:
        result = await provider.parse_structured(
            task=OpenAITask.STRUCTURED_EXTRACTION,
            response_model=SmokeOutput,
            instructions="Return the requested schema. The status must be exactly 'ok'.",
            input_text="Connectivity smoke test.",
            max_output_tokens=32,
        )
        clauses = parse_contract(ROOT / "data" / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md")
        ranked = await search_clauses_hybrid("collision damage and deductible", clauses, provider, limit=2)
        costs = await provider.cost_tracker.snapshot()
        print(
            {
                "success": result.value.status == "ok",
                "model": result.model,
                "embedding_model": provider.router.route(OpenAITask.EMBEDDING).model,
                "retrieved_clause_ids": [item.clause.clause_id for item in ranked],
                "input_tokens": result.input_tokens,
                "output_tokens": result.output_tokens,
                "estimated_cost_usd": float(result.estimated_cost_usd),
                "total_estimated_cost_usd": costs["total_usd"],
            }
        )
    finally:
        await provider.close()


if __name__ == "__main__":
    asyncio.run(main())
