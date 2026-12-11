from typing import Literal

from pydantic import BaseModel

LetterType = Literal["coverage_proposal", "decline_proposal", "review_notice"]


class OutputLetter(BaseModel):
    claim_id: str
    subject: str
    body: str
    letter_type: LetterType
    status: Literal["draft"] = "draft"
    llm_status: Literal["disabled", "generated", "unavailable", "rejected"]
