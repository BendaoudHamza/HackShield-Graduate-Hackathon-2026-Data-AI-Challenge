"""Standalone multimodal runner (tests, benchmarks, CLI). NOT the orchestrator.

It plays the orchestrator's role only as far as needed to call the agents
through the official boundary: it builds a contract `AgentInput` (with safely
resolved `AttachmentRef`s) and calls each SpecialistAgent.

Usage:
  python -m backend.multimodal.pipeline data/synthetic-dataset/claims.json
  python -m backend.multimodal.pipeline data/sample-claim/claim.json
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

from backend.multimodal.agents import AudioAgent, DocumentAgent, FormAgent, VisionAgent
from backend.multimodal.common.security import UnsafePathError, check_file, resolve_within, slug
from backend.multimodal.compat import AgentInput, AttachmentRef
from backend.multimodal.contracts import REPO_ROOT, err
from backend.multimodal.form.agent import normalize_attachments

DATA_ROOT = REPO_ROOT / "data"
RESULTS_DIR = REPO_ROOT / "results" / "multimodal"
_MEDIA = {"svg": "image", "png": "image", "jpeg": "image", "webp": "image", "pdf": "pdf", "text": "pdf", "audio": "audio"}


def build_agent_input(form: dict[str, Any], form_path: Path, data_root: Path = DATA_ROOT) -> tuple[AgentInput, list[dict]]:
    claim_id = str(form.get("claim_id") or "UNKNOWN")
    items, problems = normalize_attachments(form.get("attachments"))
    routing_errors = [err("invalid_input", p).model_dump() for p in problems]
    atts: list[AttachmentRef] = []
    for i, item in enumerate(items):
        try:
            path = resolve_within(data_root, item["ref"], base=form_path.parent)
            check = check_file(path)
        except (UnsafePathError, FileNotFoundError, ValueError) as exc:
            routing_errors.append(err("invalid_input", str(exc), item["name"]).model_dump())
            continue
        atts.append(AttachmentRef(
            attachment_id=f"att-{slug(claim_id)}-{i + 1}-{slug(Path(item['name']).stem)}",
            media_type=_MEDIA.get(check.kind, "unknown"), path=str(path), filename=item["name"],
            size_bytes=check.size_bytes, sha256=check.sha256, source_ref_base=item["name"],
        ))
    run_id = f"run-local-{slug(claim_id)}"
    domain = str(form.get("domain") or "auto")
    return AgentInput(claim_id=claim_id, domain=domain, form_data=form, attachments=atts, run_id=run_id), routing_errors


def run_claim(form: dict[str, Any], form_path: Path) -> dict[str, Any]:
    started = time.perf_counter()
    agent_input, routing_errors = build_agent_input(form, form_path)
    form_ref = form_path.name
    reports = [FormAgent(form_ref_base=form_ref).report(agent_input),
               DocumentAgent().report(agent_input), VisionAgent().report(agent_input), AudioAgent().report(agent_input)]
    return {
        "claim_id": agent_input.claim_id,
        "run_id": agent_input.run_id,
        "routing_errors": routing_errors,
        "results": [r.result.model_dump(mode="json") for r in reports],
        "artifacts": {r.agent: r.artifacts for r in reports},
        "evidences": [e.model_dump(mode="json") for r in reports for e in r.result.evidences],
        "total_latency_ms": round((time.perf_counter() - started) * 1000, 2),
    }


def load_forms(path: Path) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, list) else [data]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("form_file", type=Path)
    parser.add_argument("--out", type=Path, default=RESULTS_DIR)
    parser.add_argument("--no-artifacts", action="store_true", help="omit UI artifacts from the output files")
    args = parser.parse_args(argv)
    form_path = args.form_file.resolve()
    args.out = args.out.resolve()
    args.out.mkdir(parents=True, exist_ok=True)
    for form in load_forms(form_path):
        out = run_claim(form, form_path)
        if args.no_artifacts:
            out["artifacts"] = {}
        dest = args.out / f"{slug(out['claim_id'], 60)}.multimodal.json"
        dest.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        statuses = ", ".join(f"{r['agent_name']}={r['status']}" for r in out["results"])
        print(f"{out['claim_id']}: {len(out['evidences'])} evidences [{statuses}] {out['total_latency_ms']} ms -> {dest.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
