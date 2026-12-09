"""Execute one specialist in a killable process. Stdout is a single validated JSON result."""

import asyncio
import json
import re
import sys
import os
from ..telemetry import span
from contextlib import ExitStack

from sqlalchemy.orm import Session

from extractors import form, document, vision
from extractors._common import slug
from extractors.audio import AudioAgent
from extractors.damage import GeminiDamageDetector
from extractors.form import FormAgent
from extractors.document import DocumentAgent
from extractors.ocr import GeminiPageReader
from extractors.vision import VisionAgent
from ..agents import AgentMetrics, AgentRequest, AgentResult, extract_for_request
from ..db import engine
from .fingerprints import Fingerprints


def empty(agent, status, error):
    return AgentResult(
        agent=agent,
        status=status,
        errors=[error],
        evidences=[],
        metrics=AgentMetrics(
            duration_ms=0,
            model=None,
            input_tokens=0,
            output_tokens=0,
            estimated_cost_usd=0,
        ),
    )


def expected_id(request, evidence):
    field = evidence.attributes.field
    if request.source_type == "audio":
        return f"ev-audio-{slug(request.asset_id)}-{slug(field)}"
    if request.source_type == "image" and field == "vehicle_damage":
        locator = evidence.source_ref.removeprefix(request.source_ref)
        if match := re.fullmatch(r"#damage-([1-9][0-9]*)", locator):
            field += "-" + match[1]
    producer = {"form": form, "pdf": document, "image": vision}[request.source_type]
    return producer.evidence_id(request.asset_id, field)


async def extract(request, content):
    def loader(bound):
        if bound != request:
            raise LookupError("asset_mismatch")
        return content

    with ExitStack() as stack:
        if request.source_type == "form":
            try:
                doc = json.loads(content)
            except (ValueError, UnicodeError):
                return empty("form", "failed", "invalid_input")
            if (
                not isinstance(doc, dict)
                or doc.get("claim_id", request.claim_id) != request.claim_id
            ):
                return empty("form", "failed", "invalid_input")
            adapter = FormAgent(loader)
        elif request.source_type == "image":
            db = stack.enter_context(Session(engine()))
            stack.enter_context(db.begin())
            adapter = VisionAgent(
                loader, Fingerprints(db), detector=GeminiDamageDetector()
            )
        elif request.source_type == "pdf":
            adapter = DocumentAgent(loader, reader=GeminiPageReader())
        else:
            adapter = AudioAgent(loader)
        result = await extract_for_request(adapter, request)
        if any(e.evidence_id != expected_id(request, e) for e in result.evidences):
            return empty(result.agent, "failed", "schema_invalid")
        return result


if __name__ == "__main__":
    req = AgentRequest.model_validate_json(sys.argv[1])
    with span(
        claim_id=req.claim_id,
        job_id=os.getenv("CS_JOB_ID") or None,
        trace_id=os.getenv("CS_TRACE_ID") or req.asset_id,
        agent=req.source_type,
    ):
        print(asyncio.run(extract(req, sys.stdin.buffer.read())).model_dump_json())
