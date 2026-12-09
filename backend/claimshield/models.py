from typing import Annotated, Literal, Protocol, Self

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StringConstraints, model_validator

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1500)]
Identifier = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")]
Source = Literal["form", "image", "pdf", "audio", "contract"]
Score = Annotated[float, Field(ge=0, le=1)]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Evidence(Model):
    evidence_id: Annotated[str, Field(pattern=r"^ev-[a-z0-9-]+$")]
    source_type: Source
    source_ref: Text | None = None
    claim: Text
    confidence: Score
    attributes: dict[str, JsonValue] = Field(default_factory=dict)


class FraudSignal(Model):
    signal_id: Identifier
    type: Text
    severity: Literal["low", "medium", "high"]
    score_contribution: Score
    description: Text
    evidence_ids: Annotated[list[Text], Field(min_length=1)]


class Fraud(Model):
    score: Score
    signals: list[Text]
    signal_details: list[FraudSignal] | None = None


class Consistency(Model):
    status: Literal["consistent", "ambiguous", "inconsistent"]
    issues: list[Text]


class EvidenceStore(Model):
    schema_version: Literal[1] = 1
    claim_id: Identifier
    domain: Literal["auto"]
    evidences: list[Evidence]
    fraud: Fraud
    consistency: Consistency

    @model_validator(mode="after")
    def unique_ids(self) -> Self:
        if len({e.evidence_id for e in self.evidences}) != len(self.evidences):
            raise ValueError("duplicate evidence_id")
        if self.fraud.signal_details is not None:
            details = self.fraud.signal_details
            ids = {signal.signal_id for signal in details}
            if len(ids) != len(details) or ids != set(self.fraud.signals):
                raise ValueError("fraud signal identifiers do not match details")
            for signal in details:
                self.resolve(signal.evidence_ids)
        return self

    def resolve(self, citations: list[str]) -> list[Evidence]:
        index = {e.evidence_id: e for e in self.evidences}
        if not citations or any(ref not in index for ref in citations):
            raise ValueError("citation_invalid")
        return [index[ref] for ref in citations]


class ExtractionRequest(Model):
    claim_id: Identifier
    asset_id: Identifier
    source_type: Literal["form", "image", "pdf", "audio"]


class ExtractionResult(Model):
    request: ExtractionRequest
    status: Literal["ok", "invalid_input", "low_quality", "extraction_failed"]
    evidences: list[Evidence]
    diagnostic: Text | None = None

    @model_validator(mode="after")
    def validate_observations(self) -> Self:
        if self.status == "ok":
            if not self.evidences or self.diagnostic:
                raise ValueError("successful extraction requires observations only")
        elif self.evidences or not self.diagnostic:
            raise ValueError("failed extraction requires a diagnostic only")
        if any(e.source_type != self.request.source_type or not e.source_ref for e in self.evidences):
            raise ValueError("observation requires matching modality and source locator")
        return self

    def for_request(self, request: ExtractionRequest) -> list[Evidence]:
        if self.request != request:
            raise ValueError("extraction request mismatch")
        return self.evidences


class Extractor(Protocol):
    async def extract(self, request: ExtractionRequest) -> ExtractionResult: ...
