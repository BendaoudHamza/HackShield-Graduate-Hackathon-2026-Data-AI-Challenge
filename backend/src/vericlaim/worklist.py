"""The workspace's worklist: who has a claim, its tags in the claims list, and the tasks that wait on it.

Tags are facts the system already has, each with the rule that set it (shown on hover):
  new            sent less than 2 days ago and nobody reviewed it yet
  large_loss     claimed amount of LARGE_LOSS_EUR or more
  total_loss     claimed amount of TOTAL_LOSS_EUR or more: a likely total loss, to confirm with an expert
  other_driver   an accident report (constat) or another vehicle's plate was read: another driver is involved
                 (who was at fault is not known from the files)
  missing_docs   step 1 lists documents still missing

Alerts are the tasks that wait, with how long they have waited: a decision waiting for a person, a missing document,
a photo to replace.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from vericlaim.db import AttachmentFileRow, ClaimRow, DocumentExtractionRow, StaffUserRow
from vericlaim.triage import group_of, slot_of

LARGE_LOSS_EUR = 5_000
TOTAL_LOSS_EUR = 15_000
NEW_FOR_DAYS = 2

TagKey = Literal["new", "large_loss", "total_loss", "other_driver", "missing_docs"]
TAG_LABEL: dict[str, str] = {
    "new": "New claim", "large_loss": "Large loss", "total_loss": "Possible total loss",
    "other_driver": "Other driver involved", "missing_docs": "Missing documents",
}
ROLE_LABEL = {"claims_handler": "claims handler", "fraud_analyst": "fraud analyst"}
MISSING_LABEL = {"repair_estimate": "Repair estimate", "damage_photo": "Damage photo"}
SLOT_LABEL = {"damage_closeup": "damage photo", "whole_car": "whole-car photo", "number_plate": "number-plate photo"}


class Tag(BaseModel):
    key: TagKey
    label: str
    why: str  # the rule that set it, in words


class Alert(BaseModel):
    kind: Literal["decision", "document", "photo"]
    text: str  # "Waiting for the claims handler — 3 days"
    days: int


class Assignee(BaseModel):
    username: str
    name: str
    role: str


def staff_names(session: Session) -> dict[str, StaffUserRow]:
    return {u.username: u for u in session.scalars(select(StaffUserRow))}


def assignee(staff: dict[str, StaffUserRow], username: str | None) -> Assignee | None:
    user = staff.get(username or "")
    return Assignee(username=user.username, name=user.display_name, role=user.role) if user else None


def days_since(moment: datetime | None, now: datetime | None = None) -> int:
    if moment is None:
        return 0
    now = now or datetime.now(UTC)
    return max(0, (now - moment).days)


def waited(days: int) -> str:
    return "today" if days == 0 else "1 day" if days == 1 else f"{days} days"


def other_driver_claims(session: Session, claims: list[ClaimRow]) -> set[str]:
    """The claims with an accident report or another vehicle's plate read in a document."""
    ids = [c.claim_id for c in claims]
    found = set(session.scalars(select(DocumentExtractionRow.claim_id).where(
        DocumentExtractionRow.claim_id.in_(ids),
        (DocumentExtractionRow.third_party_plate.is_not(None)) | (DocumentExtractionRow.document_type == "constat"))))
    return found | {c.claim_id for c in claims if any(slot_of(p) == "constat" for p in c.attachments)}


def tags_of(claim: ClaimRow, reviewed: bool, other_driver: bool, now: datetime | None = None) -> list[Tag]:
    tags: list[Tag] = []
    if days_since(claim.created_at, now) < NEW_FOR_DAYS and not reviewed:
        tags.append(Tag(key="new", label=TAG_LABEL["new"],
                        why=f"Sent less than {NEW_FOR_DAYS} days ago, not reviewed yet"))
    amount = float(claim.estimated_amount_eur or 0)
    if amount >= TOTAL_LOSS_EUR:
        tags.append(Tag(key="total_loss", label=TAG_LABEL["total_loss"],
                        why=f"Claimed €{amount:,.0f}, at least €{TOTAL_LOSS_EUR:,}: confirm with an expert"))
    elif amount >= LARGE_LOSS_EUR:
        tags.append(Tag(key="large_loss", label=TAG_LABEL["large_loss"],
                        why=f"Claimed €{amount:,.0f}, at least €{LARGE_LOSS_EUR:,}"))
    if other_driver:
        tags.append(Tag(key="other_driver", label=TAG_LABEL["other_driver"],
                        why="An accident report or another vehicle's plate was read. "
                            "Fault is not known from the files"))
    if claim.missing_documents:
        tags.append(Tag(key="missing_docs", label=TAG_LABEL["missing_docs"],
                        why="Missing: " + ", ".join(MISSING_LABEL.get(d, d) for d in claim.missing_documents)))
    return tags


def alerts_of(claim: ClaimRow, files: dict[str, AttachmentFileRow], waiting: str | None,
              decided_at: datetime | None, settled: bool, now: datetime | None = None) -> list[Alert]:
    """The tasks that wait on the claim. Nothing once the decision is settled."""
    if settled:
        return []
    alerts: list[Alert] = []
    if waiting:
        days = days_since(decided_at, now)
        alerts.append(Alert(kind="decision", days=days,
                            text=f"Waiting for the {ROLE_LABEL.get(waiting, waiting)} — {waited(days)}"))
    since = days_since(claim.created_at, now)
    for doc in claim.missing_documents:
        alerts.append(Alert(kind="document", days=since,
                            text=f"{MISSING_LABEL.get(doc, doc)} missing — {waited(since)}"))
    for path in claim.attachments:
        f = files.get(path)
        if f is not None and f.quality == "low" and group_of(path, f.detected_type) == "photo":
            what = SLOT_LABEL.get(slot_of(path) or "", "photo")
            alerts.append(Alert(kind="photo", days=since, text=f"Customer to replace the {what} — {waited(since)}"))
    return alerts
