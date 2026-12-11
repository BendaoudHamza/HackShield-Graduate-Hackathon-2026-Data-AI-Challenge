"""Read what the step 2 agents need from Postgres, and write their results back (tables `evidences`,
`agent_runs`, and `attachment_files.phash`).
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import PurePosixPath

from sqlalchemy import any_, delete, or_, select, update
from sqlalchemy.orm import Session

from vericlaim.agents.image_agent import ImageFile
from vericlaim.agents.photo_hash import KnownPhoto
from vericlaim.db import AgentRunRow, AttachmentFileRow, ClaimRow, EvidenceRow
from vericlaim.evidence import Evidence
from vericlaim.intake import DOCUMENT_SLOTS, TOO_SMALL_NOTE

_IMAGE_TYPES = ("photo", "svg")


def claims_to_analyse(session: Session, claim_id: str | None = None) -> list[ClaimRow]:
    """One claim by id (whatever its status), or else every claim that passed step 1 (status 'received'),
    oldest first, so the photos of earlier claims are hashed before later claims are compared with them.
    """
    stmt = select(ClaimRow).order_by(ClaimRow.created_at, ClaimRow.claim_id)
    stmt = stmt.where(ClaimRow.claim_id == claim_id) if claim_id else stmt.where(ClaimRow.status == "received")
    return list(session.scalars(stmt))


def claim_images(session: Session, claim: ClaimRow) -> list[ImageFile]:
    """The usable images of a claim, in attachment order: photos and drawings that passed the quality check, and
    photos whose only problem is their size (they keep their low-quality note). Dark, blank and unreadable photos
    are left out, and so are photos of a document (sent in a document slot): the document agent reads those.
    """
    rows = session.scalars(select(AttachmentFileRow).where(
        AttachmentFileRow.path.in_(claim.attachments),
        AttachmentFileRow.detected_type.in_(_IMAGE_TYPES),
        or_(AttachmentFileRow.quality == "ok", AttachmentFileRow.quality_note == TOO_SMALL_NOTE),
    ))
    by_path = {row.path: row for row in rows}
    paths = [path for path in dict.fromkeys(claim.attachments)
             if path in by_path and not PurePosixPath(path).name.startswith(DOCUMENT_SLOTS)]
    return [ImageFile(path=path, slot=slot, kind=by_path[path].detected_type, content=by_path[path].content,
                      low_quality=by_path[path].quality_note if by_path[path].quality == "low" else None)
            for path, slot in zip(paths, _unique_slots(paths), strict=True)]


def earlier_photos(session: Session, claim: ClaimRow) -> list[KnownPhoto]:
    """The hashed photos of every claim sent before this one."""
    stmt = (
        select(ClaimRow.claim_id, AttachmentFileRow.path, AttachmentFileRow.phash)
        .join(AttachmentFileRow, AttachmentFileRow.path == any_(ClaimRow.attachments))
        .where(AttachmentFileRow.phash.is_not(None), ClaimRow.claim_id != claim.claim_id,
               ClaimRow.created_at < claim.created_at)
    )
    return [KnownPhoto(claim_id=c, path=p, phash=h) for c, p, h in session.execute(stmt)]


def save_agent_result(session: Session, claim_id: str, agent: str, evidences: list[Evidence], errors: list[str],
                      model: str | None, hashes: dict[str, str] | None = None,
                      seconds: float | None = None) -> AgentRunRow:
    """Replace the agent's records for this claim, store the photo hashes, and log the run with how long it took.
    One transaction.
    """
    session.execute(delete(EvidenceRow).where(EvidenceRow.claim_id == claim_id, EvidenceRow.agent == agent))
    session.add_all(EvidenceRow(claim_id=claim_id, agent=agent, **e.model_dump()) for e in evidences)
    for path, phash in (hashes or {}).items():
        session.execute(update(AttachmentFileRow).where(AttachmentFileRow.path == path).values(phash=phash))
    run = AgentRunRow(claim_id=claim_id, agent=agent, status="error" if errors else "ok", model=model,
                      evidence_count=len(evidences), errors=errors, seconds=seconds)
    session.add(run)
    session.commit()
    return run


def load_evidences(session: Session, claim_id: str) -> list[Evidence]:
    """All the records of a claim, sorted by id."""
    rows = session.scalars(select(EvidenceRow).where(EvidenceRow.claim_id == claim_id)
                           .order_by(EvidenceRow.evidence_id))
    return [_evidence(r) for r in rows]


def load_agent_result(session: Session, claim_id: str, agent: str) -> tuple[AgentRunRow | None, list[Evidence]]:
    """One agent's latest run on a claim (None if it never ran) and the records it wrote, sorted by id."""
    run = session.scalar(select(AgentRunRow).where(AgentRunRow.claim_id == claim_id, AgentRunRow.agent == agent)
                         .order_by(AgentRunRow.run_id.desc()).limit(1))
    rows = session.scalars(select(EvidenceRow).where(EvidenceRow.claim_id == claim_id, EvidenceRow.agent == agent)
                           .order_by(EvidenceRow.evidence_id))
    return run, [_evidence(r) for r in rows]


def _evidence(row: EvidenceRow) -> Evidence:
    return Evidence(evidence_id=row.evidence_id, source_type=row.source_type, source_ref=row.source_ref,
                    claim=row.claim, confidence=row.confidence, attributes=row.attributes)


def load_runs(session: Session, claim_id: str) -> list[AgentRunRow]:
    """Every agent run on a claim, oldest first."""
    return list(session.scalars(select(AgentRunRow).where(AgentRunRow.claim_id == claim_id)
                                .order_by(AgentRunRow.run_id)))


def _unique_slots(paths: Iterable[str]) -> list[str]:
    """The slot of each file is its name without extension; a repeated name gets -2, -3... so ids stay unique."""
    seen: dict[str, int] = {}
    slots = []
    for path in paths:
        stem = PurePosixPath(path).stem
        seen[stem] = seen.get(stem, 0) + 1
        slots.append(stem if seen[stem] == 1 else f"{stem}-{seen[stem]}")
    return slots
