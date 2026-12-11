"""Where a claim is, as the customer sees it on 'Track my claim': Received -> Being reviewed -> Expert assigned ->
Decision. Never the fraud score, the route or a suspicion.

The decision comes from the latest decision and its reviews: a claims handler's confirm or override settles it, an
automatic decision is settled at once. A refusal is shown only once a claims handler has signed its letter
(letter.py): until then the claim is being reviewed by a person. Before that, the stage is the one a claims handler
set in the workspace (being reviewed, or an expert assigned), or else the one the pipeline reached.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from vericlaim.db import ClaimEventRow, ClaimRow, DecisionRow, LetterRow
from vericlaim.reviews import reviews_of

Stage = Literal["received", "reviewing", "expert", "decided"]
SetStage = Literal["reviewing", "expert"]  # what a person can set; a decision is made with a review
STAGE_CHANGED = "stage_changed"  # the claim_events kind


@dataclass
class CustomerStage:
    stage: Stage
    by_person: bool  # a person (an advisor) is looking at the claim, not only the system
    expert: str | None  # the expert's name, when one was assigned and named
    expert_assigned: bool  # an expert was assigned at some point (shown done once decided)
    outcome: str | None  # covered | not_covered, once decided
    amount_eur: float | None  # what will be paid, once decided and covered


def stage_events(session: Session, claim_id: str) -> list[ClaimEventRow]:
    """The stages people set on the claim, oldest first."""
    return list(session.scalars(select(ClaimEventRow).where(ClaimEventRow.claim_id == claim_id,
                                                            ClaimEventRow.kind == STAGE_CHANGED)
                                .order_by(ClaimEventRow.event_id)))


def refusal_signed(session: Session, decision_id: int) -> bool:
    """Whether a claims handler signed a refusal letter for this decision."""
    return session.scalar(select(LetterRow.letter_id).where(
        LetterRow.decision_id == decision_id, LetterRow.outcome == "not_covered", LetterRow.status == "signed")
        .limit(1)) is not None


def customer_stage(session: Session, row: ClaimRow) -> CustomerStage:
    """Where the claim is for the customer (see the module docstring). A stage set by a person wins over an
    automatic decision: a claims handler who assigns an expert takes the claim back from the system.
    """
    decision = session.scalars(select(DecisionRow).where(DecisionRow.claim_id == row.claim_id)
                               .order_by(DecisionRow.decision_id.desc())).first()
    events = stage_events(session, row.claim_id)
    set_by_staff = (events[-1].detail or {}) if events else None
    expert_assigned = any((e.detail or {}).get("stage") == "expert" for e in events)
    expert_now = set_by_staff is not None and set_by_staff.get("stage") == "expert"
    expert_name = set_by_staff.get("expert") if expert_now else None

    letter_waits = False  # a refusal whose letter a claims handler has not signed yet
    if decision is not None:
        settled = [r for r in reviews_of(session, decision.decision_id) if r.action in ("confirm", "override")]
        if settled:
            if settled[-1].decision == "covered" or refusal_signed(session, decision.decision_id):
                return CustomerStage("decided", True, None, expert_assigned, settled[-1].decision,
                                     settled[-1].eligible_amount_eur)
            letter_waits = True
        elif decision.route == "automatic" and set_by_staff is None:
            if decision.decision == "covered" or refusal_signed(session, decision.decision_id):
                return CustomerStage("decided", decision.decision != "covered", None, False, decision.decision,
                                     decision.record.get("eligible_amount_eur"))
            letter_waits = True
    if expert_now:
        return CustomerStage("expert", True, expert_name, True, None, None)
    by_person = letter_waits or set_by_staff is not None or row.status == "human_review" or (
        decision is not None and decision.route != "automatic")
    if decision is None and not by_person:
        return CustomerStage("received", False, None, expert_assigned, None, None)
    return CustomerStage("reviewing", by_person, None, expert_assigned, None, None)
