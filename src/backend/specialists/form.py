"""Evidence from the claim form fields.

Owner: Achraf. Signatures are fixed by docs/CONTRACT.md.
"""

from __future__ import annotations

from models import Claim, Evidence


def extract_form(claim: Claim) -> list[Evidence]:
    """Incident date, type, description and declared amount."""
    raise NotImplementedError
