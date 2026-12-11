"""Small helpers shared by the specialists."""

from __future__ import annotations

import re
import unicodedata
from decimal import Decimal


def fold_text(text: str) -> str:
    """Fold text to ASCII lowercase with collapsed whitespace."""
    decomposed = unicodedata.normalize("NFKD", text)
    ascii_text = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", ascii_text).strip().lower()


def unique_evidence_id(base: str, taken: set[str]) -> str:
    """Return ``base`` or the first free ``base-<n>`` suffix.

    The repository contract forbids duplicate identifiers; deterministic suffixes keep
    repeated attachments distinguishable (``ev-pdf-estimate-amount-2``).
    """
    if base not in taken:
        return base
    index = 2
    while f"{base}-{index}" in taken:
        index += 1
    return f"{base}-{index}"


def json_number(value: Decimal) -> int | float:
    """Render a Decimal as a JSON number without a spurious decimal part."""
    if value == value.to_integral_value():
        return int(value)
    return float(value)


def format_amount(value: Decimal) -> str:
    """Render an amount without trailing zeros (``1850``, ``1850.5``)."""
    normalized = value.normalize()
    if normalized == normalized.to_integral_value():
        return f"{normalized:.0f}"
    return f"{normalized:.2f}"
