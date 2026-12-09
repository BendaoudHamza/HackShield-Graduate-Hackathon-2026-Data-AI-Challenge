"""v1 producer boundary. Legacy snapshot and extraction readers live in models."""

from datetime import date
from typing import Annotated, Literal, Protocol, Self

from pydantic import Field, JsonValue, model_validator

from .models import Evidence, Identifier, Model, Source, Text

Agent = Literal["form", "document", "vision", "audio", "contract"]
MODALITY = {"form": "form", "document": "pdf", "vision": "image", "audio": "audio", "contract": "contract"}
ErrorCode = Literal["invalid_input", "missing_document", "low_quality", "extraction_failed",
                    "model_unavailable", "schema_invalid", "citation_invalid"]
FieldName = Literal[
    "policy_id", "incident_date", "incident_type", "incident_description", "incident_location",
    "reported_date", "vehicle_registration", "vehicle_make", "vehicle_model", "vehicle_vin",
    "estimated_amount_eur", "vehicle_damage", "damage_type", "vehicle_part", "severity", "bbox",
    "mask_ref", "image_quality", "image_hash", "duplicate_image_match", "repair_amount_eur",
    "estimate_date", "invoice_date", "repair_items", "garage_name", "document_type",
    "detected_language", "effective_from", "effective_to", "coverage", "exclusions",
    "deductible_eur", "policy_clause", "transcript",
]


class ObservationAttributes(Model):
    model_config = {"extra": "allow"}
    __pydantic_extra__: dict[str, JsonValue] = Field(init=False)
    field: FieldName
    value: JsonValue
    extraction_method: Text

    @model_validator(mode="after")
    def normalized_value(self) -> Self:
        value = self.value
        if value is None:
            return self
        if self.field.endswith("_eur") and type(value) not in (int, float):
            raise ValueError("EUR amount must be numeric")
        if self.field.endswith("_date") or self.field in {"effective_from", "effective_to"}:
            if not isinstance(value, str):
                raise ValueError("date must be ISO 8601")
            date.fromisoformat(value)
        box = value if self.field == "bbox" else None
        if self.field == "vehicle_damage" and isinstance(value, dict):
            box = value.get("bbox")
        if box is not None:
            if (not isinstance(box, list) or len(box) != 4
                    or any(type(n) not in (float, int) or not 0 <= n <= 1 for n in box)
                    or box[0] >= box[2] or box[1] >= box[3]):
                raise ValueError("invalid normalized bounding box")
        return self


class Observation(Evidence):
    source_ref: Text
    attributes: ObservationAttributes


class AgentMetrics(Model):
    duration_ms: Annotated[float, Field(ge=0)]
    model: Text | None
    input_tokens: Annotated[int, Field(ge=0)] | None
    output_tokens: Annotated[int, Field(ge=0)] | None
    estimated_cost_usd: Annotated[float, Field(ge=0)] | None


class AgentResult(Model):
    agent: Agent
    status: Literal["success", "partial", "failed", "skipped"]
    evidences: list[Observation]
    errors: list[ErrorCode]
    metrics: AgentMetrics

    @model_validator(mode="after")
    def validate_result(self) -> Self:
        if any(item.source_type != MODALITY[self.agent] for item in self.evidences):
            raise ValueError("agent modality mismatch")
        if len({item.evidence_id for item in self.evidences}) != len(self.evidences):
            raise ValueError("duplicate evidence_id")
        if self.status == "success" and self.errors:
            raise ValueError("successful extraction has errors")
        if self.status in {"failed", "partial"} and not self.errors:
            raise ValueError("failed or partial extraction requires an error")
        if self.status in {"skipped", "failed"} and self.evidences:
            raise ValueError("failed or skipped extraction returned evidence")
        if self.status == "partial" and not self.evidences:
            raise ValueError("partial extraction requires observations")
        return self


class AgentRequest(Model):
    claim_id: Identifier
    asset_id: Identifier
    source_type: Source
    source_ref: Text


class ExtractionAgent(Protocol):
    async def extract(self, request: AgentRequest) -> AgentResult: ...


async def extract_for_request(agent: ExtractionAgent, request: AgentRequest) -> AgentResult:
    """Bind the returned observations to this invocation, including the source locator."""
    result = AgentResult.model_validate((await agent.extract(request)).model_dump())
    if MODALITY[result.agent] != request.source_type:
        raise ValueError("agent modality mismatch")
    if any(item.source_ref != request.source_ref and not item.source_ref.startswith(request.source_ref + "#")
           for item in result.evidences):
        raise ValueError("asset source mismatch")
    return result
