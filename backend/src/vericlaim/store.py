"""Write step 1 results to Postgres, and load the repo data."""

from __future__ import annotations

import json
import time
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import any_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, defer

from vericlaim.agents.form_agent import FORM_AGENT, form_records
from vericlaim.clauses import load_default_contract
from vericlaim.config import Settings
from vericlaim.db import AgentRunRow, AttachmentFileRow, ClaimRow, PolicyRow
from vericlaim.evidence_store import save_agent_result
from vericlaim.intake import FileCheck, IntakeResult, Policy, check_file, validate_claim


def seed_policies(session: Session, policies_path: Path) -> int:
    """Read policies.json and write each policy into the `policies` table. A policy that is already there is
    updated. Returns how many policies were read.
    """
    items = json.loads(policies_path.read_text(encoding="utf-8"))
    for raw in items:
        policy = Policy.model_validate(raw)
        values = policy.model_dump()
        stmt = insert(PolicyRow).values(**values)
        session.execute(stmt.on_conflict_do_update(index_elements=[PolicyRow.policy_id], set_=values))
    session.commit()
    return len(items)


def load_policies(session: Session) -> dict[str, Policy]:
    """Read all the policies from Postgres, as a dict: policy_id -> Policy."""
    return {
        row.policy_id: Policy(policy_id=row.policy_id, product=row.product, effective_from=row.effective_from,
                              effective_to=row.effective_to, coverage=list(row.coverage),
                              deductible_eur=float(row.deductible_eur))
        for row in session.scalars(select(PolicyRow))
    }


def _as_sent(raw: dict[str, Any]) -> dict[str, Any]:
    """For a claim that failed the schema: keep every field that can still be stored as it was sent, and leave
    the broken ones empty (None), so a person can review the claim.
    """
    incident = raw.get("incident") if isinstance(raw.get("incident"), dict) else {}

    def text(value: Any) -> str | None:
        """Return the text without spaces around it, or None if it is not text or is empty."""
        return value.strip() if isinstance(value, str) and value.strip() else None

    try:
        incident_date = date.fromisoformat(incident["date"]) if isinstance(incident.get("date"), str) else None
    except ValueError:
        incident_date = None
    amount = raw.get("estimated_amount_eur")
    attachments = raw.get("attachments") if isinstance(raw.get("attachments"), list) else []
    return {
        "policy_id": text(raw.get("policy_id")),
        "incident_date": incident_date,
        "incident_type": text(incident.get("type")),
        "incident_description": text(incident.get("description")),
        "incident_location": text(incident.get("location")),
        "estimated_amount_eur": amount if isinstance(amount, (int, float)) and not isinstance(amount, bool) else None,
        "attachments": [a for a in attachments if isinstance(a, str)],
        "reported_by": text(raw.get("reported_by")),
    }


def save_claim_file(session: Session, path: str, check: FileCheck, content: bytes) -> None:
    """Store (or replace) the bytes and the check of one file in `attachment_files`."""
    values = dict(path=path, detected_type=check.detected_type, content_type=check.content_type,
                  quality=check.quality, quality_note=check.note, sha256=check.sha256,
                  size_bytes=check.size_bytes, content=content)
    stmt = insert(AttachmentFileRow).values(**values)
    session.execute(stmt.on_conflict_do_update(index_elements=[AttachmentFileRow.path], set_=values))


def save_claim(
    session: Session,
    claim_id: str,
    raw: dict[str, Any],
    result: IntakeResult,
    files: dict[str, tuple[FileCheck, bytes]],
) -> ClaimRow:
    """Write one claim to Postgres after step 1: its files go into `attachment_files`, its row goes into `claims`
    with the status and the errors, and its form, missing-document and policy records go into `evidences`. The
    claim is always saved, valid or not. Saving the same claim_id again replaces it.
    """
    for path, (check, content) in files.items():
        save_claim_file(session, path, check, content)

    if result.claim is not None:
        c = result.claim
        fields = {
            "policy_id": c.policy_id, "incident_date": c.incident.date, "incident_type": c.incident.type,
            "incident_description": c.incident.description, "incident_location": c.incident.location,
            "estimated_amount_eur": c.estimated_amount_eur, "attachments": c.attachments,
            "reported_by": c.reported_by,
        }
    else:
        fields = _as_sent(raw)

    row = session.get(ClaimRow, claim_id)
    if row is None:
        row = ClaimRow(claim_id=claim_id)
        session.add(row)
    for key, value in fields.items():
        setattr(row, key, value)
    row.status = result.status
    row.error_state = result.error_state
    row.validation_errors = [issue.model_dump() for issue in result.validation_errors]
    row.missing_documents = result.missing_documents
    session.commit()
    run_form_agent(session, row)
    session.refresh(row)
    return row


def run_form_agent(session: Session, claim: ClaimRow) -> AgentRunRow:
    """Write the claim's ev-form-*, ev-missing-* and ev-policy-* records from what is stored, replacing the old ones.
    A file with the same bytes as a file of a claim stored earlier is named with that claim.
    """
    start = time.perf_counter()
    policy = session.get(PolicyRow, claim.policy_id) if claim.policy_id else None
    files = {f.path: f for f in session.scalars(select(AttachmentFileRow).options(defer(AttachmentFileRow.content))
                                                .where(AttachmentFileRow.path.in_(claim.attachments)))}
    earlier: dict[str, list[str]] = {}
    sent_before = (select(AttachmentFileRow.sha256, ClaimRow.claim_id)
                   .join(ClaimRow, AttachmentFileRow.path == any_(ClaimRow.attachments))
                   .where(AttachmentFileRow.sha256.in_([f.sha256 for f in files.values()]),
                          ClaimRow.claim_id != claim.claim_id, ClaimRow.created_at < claim.created_at)
                   .order_by(ClaimRow.created_at, ClaimRow.claim_id))
    for sha256, other in session.execute(sent_before):
        if other not in earlier.setdefault(sha256, []):
            earlier[sha256].append(other)
    return save_agent_result(session, claim.claim_id, FORM_AGENT, form_records(claim, policy, files, earlier), [],
                             model=None, seconds=round(time.perf_counter() - start, 3))


def load_dataset(session: Session, settings: Settings, dataset: Path | None = None) -> list[ClaimRow]:
    """Load a dataset folder into Postgres (the synthetic dataset unless `dataset` is given): policies.json and the
    contract first, then each claim of claims.json with its files, after running step 1 on it. Paths like
    '../sample-claim/x.svg' are stored as 'data/sample-claim/x.svg'. Safe to run again.
    """
    dataset = dataset or settings.dataset_dir
    seed_policies(session, dataset / "policies.json")
    contract = dataset / "contracts" / settings.contract_path.name
    load_default_contract(session, contract if contract.exists() else settings.contract_path)
    policies = load_policies(session)
    data_root = (settings.repo_root / "data").resolve()
    rows = []
    for item in json.loads((dataset / "claims.json").read_text(encoding="utf-8")):
        raw = dict(item)
        files: dict[str, tuple[FileCheck, bytes]] = {}
        paths = []
        for listed in item.get("attachments", []):
            # "../sample-claim/x.svg" (relative to the dataset folder) -> "data/sample-claim/x.svg"
            resolved = (dataset / listed).resolve()
            if not resolved.is_relative_to(data_root):
                paths.append(listed)  # outside data/: kept as sent, never read
                continue
            path = resolved.relative_to(settings.repo_root.resolve()).as_posix()
            paths.append(path)
            if resolved.is_file():
                content = resolved.read_bytes()
                files[path] = (check_file(resolved.name, content), content)
        raw["attachments"] = paths
        result = validate_claim(raw, policies, {p: f[0] for p, f in files.items()}, settings.effective_today())
        rows.append(save_claim(session, str(item.get("claim_id")), raw, result, files))
    return rows
