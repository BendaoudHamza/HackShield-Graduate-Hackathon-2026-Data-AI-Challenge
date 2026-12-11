"""Smoke-test the Vision Agent on official synthetic SVG illustrations."""

import argparse
import asyncio
import json
from pathlib import Path
import statistics
from typing import Any

from app.agents.vision_agent import VisionAgent
from app.clients.vision_client import VisionServiceClient
from app.ingestion.pipeline import ingest_claim


WARMUPS = 2
REQUESTS = 10


def _summary(values: list[float]) -> dict[str, float]:
    if not values:
        return {"mean": 0.0, "median": 0.0, "max": 0.0}
    return {
        "mean": statistics.fmean(values),
        "median": statistics.median(values),
        "max": max(values),
    }


async def run(claim_path: Path) -> dict[str, Any]:
    raw_claim = json.loads(claim_path.read_text(encoding="utf-8"))
    ingestion = ingest_claim(raw_claim, claim_path.parent, claim_path.parent)
    if ingestion.claim is None:
        raise RuntimeError("Official demonstration claim did not validate through ingestion.")
    images = [item for item in ingestion.attachments if item.classification.file_format == "svg"]
    if len(images) < 3:
        raise RuntimeError("At least three official SVG illustrations are required for the smoke test.")
    images = images[:3]

    client = VisionServiceClient()
    readiness = await client.get_health()
    if not readiness.get("available"):
        raise RuntimeError("Vision Service is not ready; start the model container before benchmarking.")
    agent = VisionAgent(client)
    for index in range(WARMUPS):
        warmup = await agent.analyze(images[index % len(images)])
        if warmup.status != "success":
            raise RuntimeError(f"Vision Agent warmup failed with code {warmup.errors[0].code if warmup.errors else 'unknown'}.")

    results: list[tuple[str, dict[str, float], str, list[dict[str, Any]]]] = []
    for index in range(REQUESTS):
        attachment = images[index % len(images)]
        result = await agent.analyze(attachment)
        evidence = [
            {
                "damage_class": item.attributes["damage_class"],
                "confidence": item.confidence,
                "bbox_xyxy": item.attributes["bbox_xyxy"],
            }
            for item in result.evidence
        ]
        results.append((attachment.source_ref, result.timings_ms, result.status, evidence))
        if result.status != "success":
            break

    metrics: dict[str, dict[str, float]] = {}
    for name in ("preparation", "service_request", "inference", "total"):
        metrics[name] = _summary([timings[name] for _, timings, _, _ in results if name in timings])
    per_image: dict[str, dict[str, Any]] = {}
    for attachment in images:
        selected = [(timings, status, evidence) for ref, timings, status, evidence in results if ref == attachment.source_ref]
        sample = next((evidence for ref, _, status, evidence in results if ref == attachment.source_ref and status == "success"), [])
        per_image[attachment.source_ref] = {
            "requests": len(selected),
            "successful": sum(status == "success" for _, status, _ in selected),
            "mean_total_ms": statistics.fmean(timings["total"] for timings, _, _ in selected),
            "first_success_detections": sample,
        }
    return {
        "dataset": "official AXA demonstration claim synthetic SVG illustrations",
        "model_version": readiness.get("model_version"),
        "model_load_ms": readiness.get("model_load_ms"),
        "warmup_requests": WARMUPS,
        "measured_requests": REQUESTS,
        "successful_requests": sum(status == "success" for _, _, status, _ in results),
        "failed_requests": sum(status != "success" for _, _, status, _ in results),
        "latency_ms": metrics,
        "per_image": per_image,
        "endpoint": "POST /api/v1/predict via VisionAgent and VisionServiceClient",
        "classification_note": "Synthetic illustrations are operational smoke-test inputs, not a damage-accuracy benchmark.",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--claim",
        type=Path,
        default=Path("/app/data/sample-claim/claim.json"),
        help="Path to the authorized AXA demonstration claim JSON.",
    )
    args = parser.parse_args()
    print(json.dumps(asyncio.run(run(args.claim)), indent=2))


if __name__ == "__main__":
    main()
