"""What a person does with the arbiter's decision (spec 002 phase B, spec 003). The arbiter only proposes on the
human_review and fraud_review routes; these rules say who settles the claim, and in which order:

    fraud_review   the fraud analyst first: clear the suspicion (then a claims handler decides) or confirm it
                   (the claim is not paid and goes to an investigation; a suspicion is never a proof)
    human_review   a claims handler: confirm the proposal, or override it with covered or not covered, paying at
                   most what the customer claimed
    automatic      nobody has to; a claims handler may still override it

A fraud analyst never approves a payment: only a claims handler sets a decision. A review is signed (the name of the
signed-in person, from their session), gives its reason, and names the decision it was made on, so a claim decided
again in the meantime is refused instead of settled blind. Reviews are only added: the arbiter's record stays as it
was made.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field, StringConstraints, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from vericlaim.db import ClaimRow, DecisionRow, ReviewRow

Action = Literal["confirm", "override", "clear_suspicion", "confirm_suspicion"]
Reviewer = Literal["claims_handler", "fraud_analyst"]
HANDLER_ACTIONS = ("confirm", "override")
FRAUD_ACTIONS = ("clear_suspicion", "confirm_suspicion")
SETTLING_ACTIONS = ("confirm", "override", "confirm_suspicion")  # after one of these nobody else has to act


class ReviewIn(BaseModel):
    """One review, as the workspace sends it. `decision` and `eligible_amount_eur` only with override."""

    decision_id: int
    action: Action
    decision: Literal["covered", "not_covered"] | None = None
    eligible_amount_eur: float | None = Field(default=None, ge=0)
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]

    @model_validator(mode="after")
    def _decision_only_with_override(self) -> ReviewIn:
        if self.action != "override":
            if self.decision is not None or self.eligible_amount_eur is not None:
                raise ValueError(f"{self.action} keeps the decision: send no decision and no amount")
        elif self.decision is None:
            raise ValueError("an override needs the new decision: covered or not_covered")
        elif (self.decision == "covered") != (self.eligible_amount_eur is not None):
            raise ValueError("covered needs the eligible amount; not_covered has none")
        return self


class ReviewOut(BaseModel):
    review_id: int
    decision_id: int
    role: str
    reviewer: str
    action: str
    decision: str | None
    eligible_amount_eur: float | None
    reason: str
    reviewed_at: datetime


def review_out(row: ReviewRow) -> ReviewOut:
    return ReviewOut(review_id=row.review_id, decision_id=row.decision_id, role=row.role, reviewer=row.reviewer,
                     action=row.action, decision=row.decision, eligible_amount_eur=row.eligible_amount_eur,
                     reason=row.reason, reviewed_at=row.reviewed_at)


def reviews_of(session: Session, decision_id: int) -> list[ReviewRow]:
    """The reviews of one decision, oldest first."""
    return list(session.scalars(select(ReviewRow).where(ReviewRow.decision_id == decision_id)
                                .order_by(ReviewRow.review_id)))


def waiting_for(route: str, actions: list[str]) -> Reviewer | None:
    """Who has to act next on a decision, given the actions already taken on it; None when nobody has to."""
    if any(a in SETTLING_ACTIONS for a in actions) or route == "automatic":
        return None
    if route == "fraud_review" and "clear_suspicion" not in actions:
        return "fraud_analyst"
    return "claims_handler"


def add_review(session: Session, decision: DecisionRow, role: str | None, reviewer: str | None,
               review: ReviewIn) -> ReviewRow:
    """Check the review against the role and the decision's state, then store it (403 or 409 when it is refused)."""
    if review.action in FRAUD_ACTIONS and role != "fraud_analyst":
        raise HTTPException(status_code=403, detail="only the Fraud analyst can clear or confirm a suspicion")
    if review.action in HANDLER_ACTIONS and role != "claims_handler":
        raise HTTPException(status_code=403, detail="only the Claims handler can confirm or override a decision")
    if not (reviewer or "").strip():
        raise HTTPException(status_code=400, detail="a review is signed: the reviewer's name is missing")
    if review.decision_id != decision.decision_id:
        raise HTTPException(status_code=409, detail="the claim was decided again since: read the new decision first")
    actions = [r.action for r in reviews_of(session, decision.decision_id)]
    if any(a in SETTLING_ACTIONS for a in actions):
        raise HTTPException(status_code=409, detail="this decision has already been settled")
    waiting = waiting_for(decision.route, actions)
    if review.action in FRAUD_ACTIONS and waiting != "fraud_analyst":
        raise HTTPException(status_code=409, detail="there is no suspicion to clear or confirm on this decision")
    if review.action in HANDLER_ACTIONS and waiting == "fraud_analyst":
        raise HTTPException(status_code=409, detail="the fraud analyst has to clear the suspicion first")
    if review.action == "confirm" and decision.decision == "undetermined":
        raise HTTPException(status_code=409, detail="an undetermined decision cannot be confirmed: override it with "
                                                    "covered or not covered")
    claimed = session.get(ClaimRow, decision.claim_id).estimated_amount_eur
    if review.eligible_amount_eur is not None and claimed is not None and review.eligible_amount_eur > float(claimed):
        raise HTTPException(status_code=422, detail=f"the eligible amount cannot be above the claimed amount "
                                                    f"({float(claimed):,.2f} EUR)")
    confirmed = review.action == "confirm"
    row = ReviewRow(claim_id=decision.claim_id, decision_id=decision.decision_id, role=role,
                    reviewer=reviewer.strip(), action=review.action, reason=review.reason,
                    decision=decision.decision if confirmed else review.decision,
                    eligible_amount_eur=decision.record.get("eligible_amount_eur") if confirmed
                    else review.eligible_amount_eur)
    session.add(row)
    session.commit()
    return row
