import math
from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    field_validator,
    model_serializer,
    model_validator,
)

SourceType = Literal["form", "image", "pdf", "audio", "contract"]


def _validate_json_value(value: Any, location: str) -> None:
    """Reject Python-only or non-finite values in data destined for JSON."""
    if value is None or isinstance(value, (str, bool, int)):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"{location} must not contain non-finite numbers")
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _validate_json_value(item, f"{location}[{index}]")
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError(f"{location} object keys must be strings")
            _validate_json_value(item, f"{location}.{key}")
        return
    raise ValueError(f"{location} must contain only JSON-compatible values")


class Evidence(BaseModel):
    """One traceable factual statement extracted from an evidence source."""

    model_config = ConfigDict(extra="allow")

    evidence_id: str = Field(pattern=r"^ev-[a-z0-9-]+$")
    source_type: SourceType
    claim: str
    confidence: float = Field(ge=0, le=1, allow_inf_nan=False)
    # These defaults allow omission while the validators below disallow explicit null.
    source_ref: str | None = None
    attributes: dict[str, Any] | None = None

    @field_validator("claim")
    @classmethod
    def claim_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("claim must not be empty or whitespace-only")
        return value

    @field_validator("confidence", mode="before")
    @classmethod
    def confidence_must_be_a_json_number(cls, value: Any) -> Any:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("confidence must be a JSON number")
        return value

    @field_validator("source_ref", mode="before")
    @classmethod
    def source_ref_must_not_be_null(cls, value: Any) -> Any:
        if value is None:
            raise ValueError("source_ref may be omitted but cannot be null")
        return value

    @field_validator("attributes", mode="before")
    @classmethod
    def attributes_must_be_a_json_object(cls, value: Any) -> Any:
        if value is None:
            raise ValueError("attributes may be omitted but cannot be null")
        if not isinstance(value, dict):
            raise ValueError("attributes must be an object")
        _validate_json_value(value, "attributes")
        return value

    @field_validator("evidence_id", "source_type", "claim", "source_ref")
    @classmethod
    def strings_must_be_strings(cls, value: Any) -> Any:
        # Pydantic v2 does not coerce non-string values to str by default. This
        # explicit validator documents that contract and protects future config.
        if not isinstance(value, str):
            raise ValueError("value must be a string")
        return value

    @model_validator(mode="before")
    @classmethod
    def extra_properties_must_be_json_compatible(cls, value: Any) -> Any:
        if isinstance(value, dict):
            known = {"evidence_id", "source_type", "claim", "confidence", "source_ref", "attributes"}
            for key, item in value.items():
                if key not in known:
                    _validate_json_value(item, f"{key}")
        return value

    @model_serializer(mode="wrap")
    def omit_absent_optional_fields(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        serialized = handler(self)
        for field_name in ("source_ref", "attributes"):
            if field_name not in self.model_fields_set:
                serialized.pop(field_name, None)
        return serialized
