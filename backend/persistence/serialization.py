from __future__ import annotations

from decimal import Decimal
from typing import Any

from bson import Decimal128, ObjectId
from pydantic import BaseModel


def to_mongo(value: Any, key: str | None = None) -> Any:
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="python", exclude_none=False)
    if isinstance(value, dict):
        return {k: to_mongo(v, k) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_mongo(item) for item in value]
    if key and key.endswith("_eur") and isinstance(value, (int, float, Decimal)):
        return Decimal128(Decimal(str(value)))
    return value


def to_public(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: to_public(v) for k, v in value.items() if k != "_id"}
    if isinstance(value, list):
        return [to_public(item) for item in value]
    if isinstance(value, Decimal128):
        return float(value.to_decimal())
    if isinstance(value, ObjectId):
        return str(value)
    return value
