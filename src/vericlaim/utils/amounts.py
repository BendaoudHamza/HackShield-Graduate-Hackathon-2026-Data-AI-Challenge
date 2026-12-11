"""Shared, locale-tolerant amount parser used by the Form Agent and the PDF Agent."""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

_SPACES = re.compile(r"[\s\u00a0\u202f]+")
_CURRENCY = re.compile(r"(?i)\b(?:EUR|euros?)\b|€")
_THOUSANDS_COMMA = re.compile(r"^\d{1,3}(?:,\d{3})+$")
_THOUSANDS_DOT = re.compile(r"^\d{1,3}(?:\.\d{3})+$")


def _to_plain_decimal(text: str, original: object) -> str:
    has_comma, has_dot = "," in text, "." in text
    if has_comma and has_dot:
        # The separator that appears last is the decimal one: 1.850,50 or 1,850.50
        decimal = "," if text.rfind(",") > text.rfind(".") else "."
        thousands = "." if decimal == "," else ","
        if text.count(decimal) > 1:
            raise ValueError(f"invalid amount: {original}")
        return text.replace(thousands, "").replace(decimal, ".")
    if has_comma:
        if _THOUSANDS_COMMA.match(text):      # 1,850 -> 1850
            return text.replace(",", "")
        if text.count(",") > 1:
            raise ValueError(f"invalid amount: {original}")
        return text.replace(",", ".")         # 1850,50 -> 1850.50
    if has_dot:
        if _THOUSANDS_DOT.match(text):        # 1.850 -> 1850
            return text.replace(".", "")
        if text.count(".") > 1:
            raise ValueError(f"invalid amount: {original}")
    return text


def parse_amount(value: object) -> int | float:
    """Return a non-negative amount. Raises ValueError for anything ambiguous or invalid.

    Convention: a separator followed by exactly three digits and nothing else is a
    thousands separator (1.850 / 1,850 -> 1850); otherwise it is a decimal separator.
    """
    if isinstance(value, bool) or value is None:
        raise ValueError("amount must be a non-negative number")
    try:
        if isinstance(value, (int, float, Decimal)):
            amount = Decimal(str(value))
        else:
            text = _SPACES.sub("", _CURRENCY.sub("", str(value)))
            if not re.fullmatch(r"\d[\d.,]*", text):
                raise ValueError(f"invalid amount: {value}")
            amount = Decimal(_to_plain_decimal(text, value))
    except InvalidOperation as exc:
        raise ValueError(f"invalid amount: {value}") from exc
    if not amount.is_finite() or amount < 0:
        raise ValueError("amount must be finite and >= 0")
    return int(amount) if amount == amount.to_integral_value() else float(amount)
