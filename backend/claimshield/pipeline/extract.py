"""Parallel, timeout-bounded adapter subprocesses. No running parser survives its deadline."""

import asyncio
from pathlib import Path
import os
import random
from ..telemetry import scope
import sys
from time import monotonic

from pydantic import Field

from ..agents import AgentRequest, AgentResult, MODALITY
from ..models import Model


class Limits(Model):
    concurrency: int = Field(default=3, ge=1, le=16)
    timeout: float = Field(default=15, gt=0, le=120)
    retries: int = Field(default=1, ge=0, le=3)

    @classmethod
    def configured(cls):
        return cls.model_validate_json(os.getenv("PIPELINE_LIMITS_JSON") or "{}")


async def invoke(request, content):
    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "claimshield.pipeline.adapter",
        request.model_dump_json(),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        env={
            **{
                k: v
                for k, v in os.environ.items()
                if k not in ("INVESTIGATOR_GRANTS_JSON", "CLAIMSHIELD_EVAL_TOKEN")
            },
            "CS_JOB_ID": scope.get().get("job_id", ""),
            "CS_TRACE_ID": scope.get().get("trace_id", ""),
            "PYTHONPATH": os.pathsep.join(
                [str(Path(__file__).resolve().parents[2]), os.getenv("PYTHONPATH", "")]
            ),
        },
    )
    try:
        out, _ = await proc.communicate(content)
        if proc.returncode:
            raise RuntimeError("adapter_failed")
        return AgentResult.model_validate_json(out)
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()


async def extract_assets(
    claim_id, assets, limits, runner=invoke, load=None, completed=None
):
    gate = asyncio.Semaphore(limits.concurrency)

    async def one(asset):
        req = AgentRequest(
            claim_id=claim_id,
            asset_id=asset["asset_id"],
            source_type=asset["source_type"],
            source_ref=asset["filename"],
        )
        async with gate:
            start = monotonic()

            observations = []
            metrics = None
            for attempt in range(1, limits.retries + 2):
                if attempt > 1:
                    await asyncio.sleep(random.uniform(0.025, 0.1 * 2 ** (attempt - 2)))
                try:
                    content = load(req.asset_id) if load else asset["content"]
                    result = await asyncio.wait_for(
                        runner(req, content), limits.timeout
                    )
                    if MODALITY[result.agent] != req.source_type or any(
                        e.source_ref != req.source_ref
                        and not e.source_ref.startswith(req.source_ref + "#")
                        for e in result.evidences
                    ):
                        raise ValueError("provenance_invalid")
                    metrics = result.metrics.model_dump(mode="json")
                    status, errors = result.status, result.errors
                    observations = [e.model_dump(mode="json") for e in result.evidences]
                    if status != "failed" or not set(errors).intersection(
                        {"model_unavailable", "extraction_failed"}
                    ):
                        break
                except TimeoutError:
                    status, errors = "failed", ["timeout"]
                except ValueError:
                    status, errors = "failed", ["schema_invalid"]
                    break
                except LookupError:
                    status, errors = "failed", ["missing_document"]
                    break
                except (OSError, RuntimeError):
                    status, errors = "failed", ["extraction_failed"]
            record = {
                "asset_id": req.asset_id,
                "source_type": req.source_type,
                "filename": req.source_ref,
                "attempts": attempt,
                "metrics": metrics,
                "duration_ms": round((monotonic() - start) * 1000, 2),
                "status": status,
                "errors": errors,
                "evidences": observations,
            }
            if completed:
                completed(record)
            return record

    return await asyncio.gather(*(one(a) for a in assets))
