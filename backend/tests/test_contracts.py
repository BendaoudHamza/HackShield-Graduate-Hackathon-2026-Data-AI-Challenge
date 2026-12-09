import json
from pathlib import Path

import jsonschema
import pytest
from pydantic import ValidationError

from claimshield.models import EvidenceStore, ExtractionResult

ROOT = Path(__file__).resolve().parents[2]


def read(path):
    return json.loads((ROOT / path).read_text())


@pytest.mark.parametrize("path", [
    "fixtures/evidence-store.json", "data/sample-claim/expected-evidence-store.json"
])
def test_portable_store(path):
    store = EvidenceStore.model_validate(read(path))
    jsonschema.validate(store.model_dump(exclude_none=True), read("contracts/evidence-store.schema.json"))
    assert store.resolve([store.evidences[0].evidence_id]) == store.evidences[:1]
    for invalid in ([], ["missing"]):
        with pytest.raises(ValueError, match="citation_invalid"):
            store.resolve(invalid)


def test_duplicate_and_raw_input_rejected():
    body = read("fixtures/evidence-store.json")
    with pytest.raises(ValidationError):
        EvidenceStore.model_validate(dict(body, attachments=["raw"]))
    body["evidences"] *= 2
    with pytest.raises(ValidationError, match="duplicate"):
        EvidenceStore.model_validate(body)


def test_degraded_extractor_is_claim_scoped():
    result = ExtractionResult.model_validate(read("fixtures/extraction-low-quality.json"))
    assert result.for_request(result.request) == []
    with pytest.raises(ValueError, match="mismatch"):
        result.for_request(result.request.model_copy(update={"claim_id": "other"}))


def test_successful_extractor_requires_matching_modality():
    request = {"claim_id": "CS-MOCK-01", "asset_id": "estimate-01", "source_type": "pdf"}
    observations = read("fixtures/evidence-store.json")["evidences"][:1]
    result = ExtractionResult(request=request, status="ok", evidences=observations)
    assert result.for_request(result.request)[0].attributes["amount_eur"] == 820
    with pytest.raises(ValidationError, match="modality"):
        ExtractionResult(request=dict(request, source_type="image"), status="ok", evidences=observations)
