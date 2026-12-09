"""Measure the audio agent on recordings with reference transcripts.

Manifest (JSON list): [{"audio": "rec1.wav", "reference": "...", "language": "fr",
"fields": {"incident_date": "2026-11-17"}}]. Paths are relative to the manifest.

Usage (from backend/):
    python -m extractors.evaluation.audio_eval --manifest eval/audio.json --output /tmp/audio-eval.json --allow-provider

Reports word and character error rates on the (possibly truncated) transcript excerpt,
language detection accuracy, the rate of fields dropped by the quote-grounding rule, and
agreement on expected fields. `--allow-provider` is required: each recording is sent to
Gemini and billed.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import time
from collections import Counter
from pathlib import Path

from claimshield.agents import AgentRequest

from ..audio import AudioAgent
from .metrics import cer, wer


def _values(result) -> dict:
    return {e.attributes.field: e.attributes for e in result.evidences}


async def evaluate(agent: AudioAgent, items: list[dict]) -> dict:
    rows = []
    statuses = Counter()
    errors = Counter()
    field_hits = field_total = 0
    for n, item in enumerate(items):
        t0 = time.perf_counter()
        request = AgentRequest(claim_id="EVAL", asset_id=f"eval{n}", source_type="audio", source_ref=item["audio"])
        result = await agent.extract(request)
        statuses[result.status] += 1
        errors.update(result.errors)
        found = _values(result)
        transcript = found.get("transcript")
        hyp = transcript.value if transcript else ""
        row = {
            "audio": item["audio"],
            "status": result.status,
            "errors": list(result.errors),
            "wer": wer(item["reference"], hyp) if transcript else None,
            "cer": cer(item["reference"], hyp) if transcript else None,
            "truncated": bool(getattr(transcript, "truncated", False)) if transcript else None,
            "language_expected": item.get("language"),
            "language_detected": found["detected_language"].value if "detected_language" in found else None,
            "seconds": round(time.perf_counter() - t0, 3),
        }
        for field, expected in (item.get("fields") or {}).items():
            field_total += 1
            field_hits += field in found and found[field].value == expected
        rows.append(row)
    scored = [r for r in rows if r["wer"] is not None]
    lang = [r for r in rows if r["language_expected"]]
    return {
        "recordings": len(items),
        "statuses": dict(statuses),
        "errors": dict(errors),
        "transcribed": len(scored),
        "wer_mean": round(statistics.mean(r["wer"] for r in scored), 4) if scored else None,
        "cer_mean": round(statistics.mean(r["cer"] for r in scored), 4) if scored else None,
        "language_accuracy": (
            round(sum(r["language_detected"] == r["language_expected"] for r in lang) / len(lang), 4) if lang else None
        ),
        "expected_field_agreement": round(field_hits / field_total, 4) if field_total else None,
        "per_recording": rows,
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--allow-provider", action="store_true", help="confirm that Gemini calls are billed")
    args = p.parse_args()
    if not args.allow_provider:
        raise SystemExit("Refusing to call Gemini without --allow-provider (each recording is billed).")
    base = args.manifest.parent.resolve()
    items = json.loads(args.manifest.read_text(encoding="utf-8"))

    def loader(request: AgentRequest) -> bytes:
        path = (base / request.source_ref).resolve()
        if base not in path.parents:
            raise FileNotFoundError(request.source_ref)  # stay inside the manifest folder
        return path.read_bytes()

    report = asyncio.run(evaluate(AudioAgent(loader), items))
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False))
    print(json.dumps({k: v for k, v in report.items() if k != "per_recording"}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
