"""Downloadable artifacts for one claim or a batch of claims.

The portal and the API share these helpers so the JSON, CSV, letter and ZIP
bundles are identical regardless of how the claim was submitted.
"""

from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from collections.abc import Sequence

from vericlaim.pipeline import PipelineResult


def claim_slug(result: PipelineResult) -> str:
    """A filesystem-safe stem derived from the claim identifier."""
    raw = result.decision.claim_id or "claim"
    slug = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw).strip("._")
    return slug or "claim"


def decision_json(result: PipelineResult) -> str:
    """Pretty JSON for the public decision object."""
    payload = result.decision.model_dump(mode="json")
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def audit_json(result: PipelineResult) -> str:
    """The audit trail around the decision: evidence, fraud, issues, timings."""
    payload = {
        "run_id": result.run_id,
        "decision": result.decision.model_dump(mode="json"),
        "fraud": (
            result.fraud.model_dump(mode="json") if result.fraud is not None else None
        ),
        "audit": (
            result.audit.model_dump(mode="json") if result.audit is not None else None
        ),
        "evidence": (
            [entry.model_dump(mode="json") for entry in result.store.evidences]
            if result.store is not None
            else []
        ),
        "issues": [issue.model_dump(mode="json") for issue in result.issues],
        "notes": result.notes,
        "timings_ms": result.timings_ms,
    }
    return json.dumps(payload, indent=2, ensure_ascii=False, default=str) + "\n"


def letter_text(result: PipelineResult) -> str:
    """The letter draft, or an explicit placeholder."""
    return (result.decision.letter or "No letter draft was produced.\n") + (
        "" if (result.decision.letter or "").endswith("\n") else "\n"
    )


def evidence_csv(result: PipelineResult) -> str:
    """EvidenceStore as a reviewer-friendly CSV."""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(["evidence_id", "source", "confidence", "conclusion"])
    if result.store is not None:
        for entry in result.store.evidences:
            writer.writerow(
                [
                    entry.evidence_id,
                    entry.source_type.value,
                    entry.confidence,
                    entry.claim,
                ]
            )
    return buffer.getvalue()


def bundle_zip(result: PipelineResult) -> bytes:
    """One ZIP containing the decision, audit, evidence and letter."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("decision.json", decision_json(result))
        archive.writestr("audit.json", audit_json(result))
        archive.writestr("evidence.csv", evidence_csv(result))
        archive.writestr("letter.txt", letter_text(result))
    return buffer.getvalue()


def batch_csv(results: Sequence[PipelineResult]) -> str:
    """A one-row-per-claim results table for a batch."""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "claim_id",
            "decision",
            "route",
            "fraud_score",
            "fraud_status",
            "eligible_amount_eur",
            "confidence",
            "citations",
            "issues",
            "run_id",
        ]
    )
    for result in results:
        decision = result.decision
        writer.writerow(
            [
                decision.claim_id,
                decision.decision.value,
                decision.route.value,
                decision.fraud_score,
                decision.fraud_status,
                decision.eligible_amount_eur,
                decision.confidence,
                len(decision.citations),
                len(result.issues),
                result.run_id,
            ]
        )
    return buffer.getvalue()


def batch_bundle_zip(results: Sequence[PipelineResult]) -> bytes:
    """A ZIP with ``results.csv`` plus one folder per claim."""
    buffer = io.BytesIO()
    used: dict[str, int] = {}
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("results.csv", batch_csv(results))
        for result in results:
            stem = claim_slug(result)
            used[stem] = used.get(stem, 0) + 1
            folder = stem if used[stem] == 1 else f"{stem}-{used[stem]}"
            archive.writestr(f"{folder}/decision.json", decision_json(result))
            archive.writestr(f"{folder}/audit.json", audit_json(result))
            archive.writestr(f"{folder}/evidence.csv", evidence_csv(result))
            archive.writestr(f"{folder}/letter.txt", letter_text(result))
    return buffer.getvalue()
