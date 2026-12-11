import json
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from app.clients.gemini import GeminiClientError
from app.clients.vision_client import VisionClientError, VisionServiceClient
from app.core.config import Settings
from app.ingestion.loader import load_claim, load_claims
from app.orchestration import claim_coordinator
from app.schemas.arbitration import ArbitrationEvidenceStore
from app.schemas.classification import SemanticCategory, SemanticClassification
from app.schemas.vision import VisionPrediction


REPO = Path(__file__).resolve().parents[2]
DATA = REPO / "data"
SAMPLE = DATA / "sample-claim"
SYNTHETIC = DATA / "synthetic-dataset"
STORE_SCHEMA = REPO / "contracts" / "evidence-store.schema.json"


@dataclass
class MockCalls:
    gemini: list[str] = field(default_factory=list)
    vision: list[str] = field(default_factory=list)
    gemini_failure: str | None = None
    vision_failure: bool = False
    no_detections: bool = False


@pytest.fixture
def providers(monkeypatch):
    calls = MockCalls()

    class FakeGemini:
        def __init__(self, *_args, **_kwargs):
            pass

        def generate_structured(self, _prompt, response_model, *, attachments, text_content):
            assert response_model is SemanticClassification
            calls.gemini.append("text" if text_content else "image")
            if calls.gemini_failure:
                raise GeminiClientError(calls.gemini_failure, "Synthetic provider failure.")
            if text_content:
                assert "DEVIS DE REPARATION" in text_content[0]
                category = SemanticCategory.REPAIR_ESTIMATE
            else:
                assert attachments[0].mime_type == "image/png"
                category = SemanticCategory.VEHICLE_PHOTO
            return SemanticClassification(category=category, confidence=0.95, reason="Synthetic provider response.")

        def close(self):
            pass

    async def fake_predict(_client, prepared):
        calls.vision.append(prepared.source_ref)
        assert prepared.prepared_mime_type == "image/png"
        assert prepared.data.startswith(b"\x89PNG")
        if calls.vision_failure:
            raise VisionClientError("vision_unavailable", "Synthetic vision failure.")
        detections = [] if calls.no_detections else [
            {"class_id": 1, "class_name": "dent", "confidence": 0.9, "bbox_xyxy": [10, 15, 40, 45]},
        ]
        return VisionPrediction(
            status="success",
            model_version="mock-v6",
            image_width=1024,
            image_height=597,
            inference_ms=2,
            detections=detections,
        )

    monkeypatch.setattr(claim_coordinator, "GeminiClient", FakeGemini)
    monkeypatch.setattr(VisionServiceClient, "predict", fake_predict)
    return calls


def _settings():
    return Settings(
        _env_file=None,
        data_dir=DATA,
        contracts_dir=STORE_SCHEMA.parent,
        gemini_api_key="mock-key",
        gemini_model="mock-model",
        groq_api_key="",
    )


async def _analyze(raw, *, base_dir=SYNTHETIC, settings=None, generate_letter=False):
    return await claim_coordinator.analyze_claim(
        raw,
        base_dir=base_dir,
        allowed_root=DATA,
        settings=settings or _settings(),
        generate_letter=generate_letter,
    )


def _synthetic_claim(suffix):
    return next(item for item in load_claims(SYNTHETIC / "claims.json") if item["claim_id"].endswith(suffix))


def _official_cases():
    expected = {item["claim_id"]: item for item in load_claims(SYNTHETIC / "expected-results.json")}
    cases = [
        pytest.param(load_claim(SAMPLE / "claim.json"), SAMPLE, None, 4, 3, id="CLM-DEMO-001"),
    ]
    counts = [(2, 1), (1, 1), (2, 1), (1, 0)]
    for raw, (gemini_count, vision_count) in zip(load_claims(SYNTHETIC / "claims.json"), counts, strict=True):
        cases.append(pytest.param(
            raw, SYNTHETIC, expected[raw["claim_id"]], gemini_count, vision_count, id=raw["claim_id"],
        ))
    return cases


@pytest.mark.asyncio
@pytest.mark.parametrize("raw,base,reference,gemini_count,vision_count", _official_cases())
async def test_official_claim_workflow(raw, base, reference, gemini_count, vision_count, providers):
    result = await _analyze(raw, base_dir=base, generate_letter=True)
    assert result.claim_id == raw["claim_id"]
    assert result.status == "success"
    assert result.errors == []
    assert result.evidence
    assert result.decision is not None
    assert result.letter is not None
    assert result.processing_ms > 0
    assert result.created_at.utcoffset() is not None
    assert len(providers.gemini) == gemini_count
    assert len(providers.vision) == vision_count
    assert result.fraud is not None
    assert result.fraud.risk_level == ("unknown" if reference is None else reference["fraud_risk"])
    assert result.evidence_store is not None
    payload = result.model_dump(mode="json")["evidence_store"]
    Draft202012Validator(json.loads(STORE_SCHEMA.read_text(encoding="utf-8"))).validate(payload)
    if reference is None:
        assert (result.decision.decision, result.decision.route) == ("undetermined", "human_review")
    elif result.claim_id == "CLM-SYN-001":
        # V6 predicts damage classes and boxes, but no grounded vehicle side.
        assert (reference["coverage_decision"], reference["route"]) == ("covered", "automatic")
        assert (result.decision.decision, result.decision.route) == ("undetermined", "human_review")
        assert "C-03" in result.decision.citations
        assert all("damage_side" not in item["attributes"]
                   for item in payload["evidences"] if item["source_type"] == "image")
    else:
        assert (result.decision.decision, result.decision.route) == (reference["coverage_decision"], reference["route"])
        assert set(reference["required_citations"]).issubset(result.decision.citations)

    if result.claim_id == "CLM-SYN-003":
        evidences = payload["evidences"]
        assert any(item["source_type"] == "form" and item["attributes"].get("estimated_amount_eur") == 9800
                   for item in evidences)
        assert any(item["source_type"] == "pdf" and item["attributes"].get("amount_eur") == 1850
                   for item in evidences)
        assert {"estimate_precedes_incident", "material_amount_gap"} == {
            signal.code for signal in result.fraud.signals
        }
    print(
        f"{result.claim_id} {result.status} {result.decision.decision}/{result.decision.route} "
        f"fraud={result.fraud.score} {result.processing_ms:.1f}ms "
        f"mock_gemini={len(providers.gemini)} mock_vision={len(providers.vision)}"
    )


@pytest.mark.asyncio
async def test_invalid_claim_stops_before_provider_calls(providers):
    result = await _analyze({"claim_id": "broken"})
    assert result.status == "failed"
    assert result.evidence == []
    assert result.decision is None
    assert result.errors
    assert not providers.gemini
    assert not providers.vision


@pytest.mark.asyncio
async def test_missing_attachment_preserves_form_and_document_evidence(providers):
    raw = _synthetic_claim("004")
    raw["attachments"].append("../sample-claim/missing.txt")
    result = await _analyze(raw)
    assert result.status == "partial"
    error = next(error for error in result.errors if error.code == "attachment_not_found")
    assert error.source_ref == "../sample-claim/missing.txt"
    assert error.recoverable
    assert {"form", "pdf"}.issubset(item.source_type for item in result.evidence)
    assert providers.gemini == ["text"]


@pytest.mark.asyncio
async def test_repeated_attachment_reuses_processing_and_evidence(providers):
    raw = _synthetic_claim("004")
    raw["attachments"].extend(raw["attachments"][:])
    result = await _analyze(raw)

    assert result.status == "success"
    assert len(result.attachments) == 2
    assert result.attachments[0].evidence_ids == result.attachments[1].evidence_ids
    assert len(result.evidence) == len({item.evidence_id for item in result.evidence})
    assert providers.gemini == ["text"]


@pytest.mark.asyncio
async def test_vision_failure_preserves_independent_document_result(providers):
    providers.vision_failure = True
    result = await _analyze(_synthetic_claim("003"))
    assert result.status == "partial"
    assert any(error.code == "vision_unavailable" for error in result.errors)
    assert {"form", "pdf"}.issubset(item.source_type for item in result.evidence)
    assert result.fraud is not None and result.fraud.risk_level == "high"
    assert result.decision is not None and result.decision.route == "fraud_review"
    assert providers.gemini == ["image", "text"]


@pytest.mark.asyncio
async def test_empty_detections_are_a_success_and_produce_no_damage_evidence(providers):
    providers.no_detections = True
    result = await _analyze(_synthetic_claim("001"))
    image = next(attachment for attachment in result.attachments if attachment.technical_format == "svg")
    assert image.status == "success"
    assert image.detection_count == 0
    assert image.evidence_ids == []
    assert all(item.source_type != "image" for item in result.evidence)
    assert result.decision is not None and result.decision.route == "human_review"


@pytest.mark.asyncio
async def test_absent_collision_declaration_keeps_mechanical_case_in_review(providers):
    raw = _synthetic_claim("004")
    raw["incident"]["description"] = "The engine stopped running."
    result = await _analyze(raw)
    assert result.status == "success"
    assert result.evidence_store is not None
    assert all("collision_reported" not in (item.attributes or {}) for item in result.evidence_store.evidences)
    assert result.fraud is not None and result.fraud.score is None
    assert result.decision is not None
    assert (result.decision.decision, result.decision.route) == ("undetermined", "human_review")


@pytest.mark.asyncio
async def test_provider_timeout_does_not_route_an_image_by_file_type(providers):
    providers.gemini_failure = "timeout"
    result = await _analyze(_synthetic_claim("001"))
    assert result.status == "partial"
    assert any(error.code == "timeout" and error.source_ref.endswith(".svg") for error in result.errors)
    assert providers.vision == []
    # The local TXT header establishes estimate routing without guessing from its extension.
    assert any(item.source_type == "pdf" for item in result.evidence)


@pytest.mark.asyncio
async def test_evidence_store_schema_failure_blocks_arbitration(providers, monkeypatch, tmp_path):
    schema = json.loads(STORE_SCHEMA.read_text(encoding="utf-8"))
    schema["properties"]["evidences"]["minItems"] = 100
    (tmp_path / STORE_SCHEMA.name).write_text(json.dumps(schema), encoding="utf-8")
    settings = _settings().model_copy(update={"contracts_dir": tmp_path})

    def unexpected_arbiter(*_args):
        pytest.fail("The arbiter must not receive an EvidenceStore that fails the official schema")

    monkeypatch.setattr(claim_coordinator, "arbitrate", unexpected_arbiter)
    result = await _analyze(_synthetic_claim("004"), settings=settings)
    assert result.status == "partial"
    assert result.evidence
    assert result.evidence_store is None
    assert result.decision is None
    assert any(error.stage == "evidence_store" for error in result.errors)


@pytest.mark.asyncio
async def test_conflicting_duplicate_ids_are_not_overwritten(providers, monkeypatch):
    original_extract = claim_coordinator.extract_form_evidence

    def conflicting_extract(claim):
        evidence = original_extract(claim)
        return [*evidence, evidence[0].model_copy(update={"claim": "Conflicting observation."})]

    monkeypatch.setattr(claim_coordinator, "extract_form_evidence", conflicting_extract)
    result = await _analyze(_synthetic_claim("004"))
    assert result.status == "partial"
    assert result.evidence_store is None
    assert result.decision is None
    assert any(error.stage == "evidence_adaptation" for error in result.errors)
    first_id = result.evidence[0].evidence_id
    assert len({item.claim for item in result.evidence if item.evidence_id == first_id}) == 2


@pytest.mark.asyncio
async def test_arbiter_receives_only_the_validated_store_and_rejects_unknown_citations(providers, monkeypatch):
    real_arbiter = claim_coordinator.arbitrate
    seen: list[ArbitrationEvidenceStore] = []

    def fake_arbitrate(store, settings):
        assert isinstance(store, ArbitrationEvidenceStore)
        assert {"claim_id", "domain", "evidences", "fraud", "consistency", "contract_reasoning"} == set(store.model_dump())
        seen.append(store)
        outcome = real_arbiter(store, settings)
        return outcome.model_copy(update={"citations": [*outcome.citations, "ev-does-not-exist"]})

    monkeypatch.setattr(claim_coordinator, "arbitrate", fake_arbitrate)
    result = await _analyze(_synthetic_claim("004"), generate_letter=True)
    assert len(seen) == 1
    assert result.evidence_store is not None
    assert result.decision is None
    assert result.letter is None
    assert any(error.code == "citation_invalid" for error in result.errors)


@pytest.mark.asyncio
async def test_letter_failure_preserves_valid_decision(providers, monkeypatch):
    def fail_letter(*_args):
        raise RuntimeError("This exception must never be exposed.")

    monkeypatch.setattr(claim_coordinator, "draft_letter", fail_letter)
    result = await _analyze(_synthetic_claim("004"), generate_letter=True)
    assert result.status == "partial"
    assert result.decision is not None and result.decision.decision == "not_covered"
    assert result.letter is None
    assert any(error.stage == "letter" for error in result.errors)
    assert "This exception must never be exposed" not in result.model_dump_json()
