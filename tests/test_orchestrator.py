"""Task 04: orchestrator and EvidenceStore assembly.

Integration tests use the real intake and extraction agents on the synthetic
data; fakes (injected extractors / intake) cover failures the data never produces.
"""

import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pymupdf
import pytest

from vericlaim.agents import document, form_policy
from vericlaim.agents.ocr import OcrResult, OcrUnavailableError, tesseract_available
from vericlaim.config import DATA_DIR, REPO_ROOT, Settings, get_settings
from vericlaim.intake import intake_claim, intake_file, load_policies
from vericlaim.models import (
    ErrorState,
    Evidence,
    IntakeResult,
    IntakeStatus,
    ProcessingStatus,
    SourceType,
    StepStatus,
)
from vericlaim.pipeline import (
    CONSISTENCY_NOT_ASSESSED,
    FRAUD_NOT_ASSESSED,
    IMAGE_AGENT_SKIPPED,
    Extractor,
    Orchestrator,
    OutputError,
    is_provisional,
    process_claim,
    process_file,
    save_result,
    save_results,
)
from vericlaim.pipeline.__main__ import main as cli_main
from vericlaim.pipeline.store import check_model, check_schema
from vericlaim.validation import load_evidence_store, validate_evidence_store

CLAIMS_FILE = DATA_DIR / "synthetic-dataset" / "claims.json"
SAMPLE_DIR = DATA_DIR / "sample-claim"
SAMPLE_FILE = SAMPLE_DIR / "claim.json"
GOLDEN = SAMPLE_DIR / "expected-evidence-store.json"
ESTIMATE_TEXT = (SAMPLE_DIR / "repair-estimate.txt").read_text(encoding="utf-8")

NORMAL_STEPS = ["claim_loading", "intake", "form_policy_extraction", "document_extraction", "image_analysis",
                "evidence_collection", "store_assembly", "model_validation", "schema_validation"]


# --- Helpers --------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def policies():
    return load_policies()


@pytest.fixture
def settings(tmp_path):
    return Settings(llm_api_key=None, llm_model=None, runs_dir=tmp_path / "runs")


@pytest.fixture(scope="module")
def synthetic(policies):
    orch = Orchestrator(policies=policies, settings=Settings(llm_api_key=None, llm_model=None, runs_dir=Path("unused")))
    return {r.claim_id: r for r in orch.process_file(CLAIMS_FILE)}


def raw_claim(*attachments, claim_id="CLM-T-001", incident_type="collision", policy_id="POL-SYN-AUTO-001", **extra):
    incident = {"date": "2026-11-17", "description": "Choc lateral en stationnement."}
    if incident_type:
        incident["type"] = incident_type
    return {"claim_id": claim_id, "policy_id": policy_id, "incident": incident,
            "estimated_amount_eur": 1850, "attachments": list(attachments), **extra}


def folder(tmp_path, *, photo=True, estimate: str | bytes | None = ESTIMATE_TEXT, estimate_name="estimate.txt"):
    """A claim folder with an optional damage photo and estimate; returns the attachment names."""
    names = []
    if photo:
        shutil.copy(SAMPLE_DIR / "damage-left-side.svg", tmp_path / "photo.svg")
        names.append("photo.svg")
    if estimate is not None:
        data = estimate.encode("utf-8") if isinstance(estimate, str) else estimate
        (tmp_path / estimate_name).write_bytes(data)
        names.append(estimate_name)
    return names


def orchestrator(policies, settings, tmp_path, **options):
    return Orchestrator(policies=policies, settings=settings, allowed_root=tmp_path, **options)


def ev(evidence_id, source_ref="fake#1", **attributes):
    return Evidence(evidence_id=evidence_id, source_type="form", source_ref=source_ref, claim="A fact.",
                    confidence=1.0, attributes=attributes or None)


def fake(name, *evidences):
    return Extractor(name, lambda intake: list(evidences))


def failing(name, message="component crashed"):
    def run(intake):
        raise RuntimeError(message)
    return Extractor(name, run)


def make_pdf(path: Path, text: str | None, *, scanned=False) -> Path:
    doc = pymupdf.open()
    page = doc.new_page()
    if text and not scanned:
        page.insert_text((72, 72), text, fontsize=11)
    elif text:
        src = pymupdf.open()
        src_page = src.new_page()
        for n, line in enumerate(text.splitlines()):
            src_page.insert_text((72, 72 + 18 * n), line, fontsize=12)
        page.insert_image(page.rect, pixmap=src_page.get_pixmap(dpi=200))
    doc.save(path)
    doc.close()
    return path


def codes(issues):
    return [i.code for i in issues]


def step_names(result):
    return [s.name for s in result.steps]


# --- A. Intake integration --------------------------------------------------------------------


def test_valid_claim_from_raw_dict(tmp_path, policies, settings):
    result = orchestrator(policies, settings, tmp_path).process_claim(raw_claim(*folder(tmp_path)), base_dir=tmp_path)
    assert result.intake_status == IntakeStatus.VALID
    assert result.processing_status == ProcessingStatus.COMPLETED and result.ok
    assert result.analysis_complete is False
    assert result.evidence_store.claim_id == result.claim_id == "CLM-T-001"
    assert result.missing_information == [] and result.errors == []
    validate_evidence_store(result.evidence_store)


def test_claim_with_missing_document_is_still_completed(tmp_path, policies, settings):
    result = orchestrator(policies, settings, tmp_path).process_claim(
        raw_claim(*folder(tmp_path, estimate=None)), base_dir=tmp_path)
    assert result.intake_status == IntakeStatus.VALID_WITH_GAPS
    assert result.processing_status == ProcessingStatus.COMPLETED  # a gap is not a processing failure
    [gap] = result.missing_information
    assert gap.item == "repair_estimate" and gap.reason == "not provided"
    assert gap.evidence_ids == ["ev-form-missing-repair-estimate"]
    assert "ev-form-missing-repair-estimate" in result.evidence_store.ids()


def test_low_quality_input(tmp_path, policies, settings):
    result = orchestrator(policies, settings, tmp_path).process_claim(
        raw_claim(*folder(tmp_path, estimate=b"")), base_dir=tmp_path)
    assert result.intake_status == IntakeStatus.LOW_QUALITY
    assert result.processing_status == ProcessingStatus.COMPLETED
    assert ErrorState.LOW_QUALITY in result.error_states
    assert "attachment_empty" in codes(result.warnings)
    [gap] = result.missing_information
    assert gap.item == "repair_estimate" and "estimate.txt" in gap.reason


def test_invalid_claim_stops_before_extraction(tmp_path, policies, settings):
    calls = []
    spy = Extractor("form_policy_extraction", lambda intake: calls.append(intake) or [])
    raw = raw_claim()
    del raw["incident"]["date"]
    result = orchestrator(policies, settings, tmp_path, extractors=[spy]).process_claim(raw, base_dir=tmp_path)
    assert result.processing_status == ProcessingStatus.INVALID_INPUT and result.intake_status == IntakeStatus.INVALID_INPUT
    assert calls == [] and result.evidence_store is None and result.evidence_count == 0
    assert result.errors and all(e.source == "intake" for e in result.errors)
    assert result.error_states == [ErrorState.INVALID_INPUT]
    skipped = [s for s in result.steps if s.status == StepStatus.SKIPPED]
    assert {s.name for s in skipped} >= {"form_policy_extraction", "image_analysis", "store_assembly"}
    assert all("invalid_input" in s.message for s in skipped)


def test_unknown_policy(tmp_path, policies, settings):
    result = orchestrator(policies, settings, tmp_path).process_claim(
        raw_claim(*folder(tmp_path), policy_id="POL-DOES-NOT-EXIST"), base_dir=tmp_path)
    assert result.processing_status == ProcessingStatus.INVALID_INPUT
    assert "unknown_policy" in codes(result.errors)


def test_multiple_claims_in_one_file(synthetic):
    assert list(synthetic) == ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"]
    assert all(r.source_ref == f"data/synthetic-dataset/claims.json#/{i}" for i, r in enumerate(synthetic.values()))


def test_intake_result_entry_point(policies, settings):
    intake = intake_file(CLAIMS_FILE, policies=policies)[0]
    result = Orchestrator(policies=policies, settings=settings).process_claim(intake)
    assert result.step("intake").status == StepStatus.SKIPPED
    assert result.processing_status == ProcessingStatus.COMPLETED
    assert result.evidence_store.evidences == form_policy.run(intake) + document.run(intake, settings=settings)


def test_malformed_claim_file(tmp_path, policies, settings):
    bad = tmp_path / "claims.json"
    bad.write_text("{not json", encoding="utf-8")
    [result] = Orchestrator(policies=policies, settings=settings).process_file(bad)
    assert result.processing_status == ProcessingStatus.INVALID_INPUT and result.claim_id is None
    assert result.step("claim_loading").status == StepStatus.FAILED
    assert codes(result.errors) == ["malformed_file"]


def test_one_bad_claim_does_not_stop_the_others(tmp_path, policies, settings):
    folder(tmp_path)
    claims = [raw_claim("photo.svg", "estimate.txt", claim_id="CLM-A"), "not a claim object",
              raw_claim("photo.svg", "estimate.txt", claim_id="CLM-C", policy_id="POL-NOPE")]
    path = tmp_path / "claims.json"
    path.write_text(json.dumps(claims), encoding="utf-8")
    results = orchestrator(policies, settings, tmp_path).process_file(path)
    assert [r.processing_status for r in results] == [ProcessingStatus.COMPLETED, ProcessingStatus.INVALID_INPUT,
                                                      ProcessingStatus.INVALID_INPUT]
    assert results[0].evidence_store is not None


# --- B. Extraction integration ----------------------------------------------------------------


def test_form_and_policy_evidence(synthetic):
    ids = synthetic["CLM-SYN-001"].evidence_store.ids()
    assert {"ev-form-incident-date", "ev-form-declared-amount", "ev-policy-effective-from",
            "ev-policy-deductible"} <= ids


def test_digital_pdf_estimate(tmp_path, policies, settings):
    make_pdf(tmp_path / "estimate.pdf", ESTIMATE_TEXT)
    names = folder(tmp_path, estimate=None) + ["estimate.pdf"]
    store = orchestrator(policies, settings, tmp_path).process_claim(raw_claim(*names), base_dir=tmp_path).evidence_store
    assert store.get("ev-pdf-document").attributes["extraction_method"] == "pymupdf"
    assert store.get("ev-pdf-estimate-amount").attributes["amount_eur"] == 1850


def test_scanned_pdf_goes_through_the_document_agent_ocr(tmp_path, policies, settings, monkeypatch):
    calls = []

    def fake_ocr(image, *, lang, tesseract_cmd=None, timeout=60):
        calls.append(lang)
        return OcrResult(text=ESTIMATE_TEXT, confidence=0.9, words=30)

    monkeypatch.setattr(document, "ocr_image", fake_ocr)  # the orchestrator itself never calls OCR
    make_pdf(tmp_path / "scan.pdf", ESTIMATE_TEXT, scanned=True)
    names = folder(tmp_path, estimate=None) + ["scan.pdf"]
    result = orchestrator(policies, settings, tmp_path).process_claim(raw_claim(*names), base_dir=tmp_path)
    assert len(calls) == 1
    store = result.evidence_store
    assert store.get("ev-pdf-document").attributes["extraction_method"] == "ocr:tesseract"
    assert store.get("ev-pdf-estimate-amount").confidence == 0.9
    assert result.missing_information == []


@pytest.mark.skipif(not tesseract_available(get_settings().tesseract_cmd), reason="Tesseract is not installed")
def test_scanned_pdf_with_real_tesseract(tmp_path, policies):
    make_pdf(tmp_path / "scan.pdf", ESTIMATE_TEXT, scanned=True)
    names = folder(tmp_path, estimate=None) + ["scan.pdf"]
    result = Orchestrator(policies=policies, allowed_root=tmp_path).process_claim(raw_claim(*names), base_dir=tmp_path)
    assert result.evidence_store.get("ev-pdf-estimate-amount").attributes["amount_eur"] == 1850


def test_empty_extraction_results(tmp_path, policies, settings):
    result = orchestrator(policies, settings, tmp_path, extractors=[fake("form_policy_extraction"),
                                                                    fake("document_extraction")]).process_claim(
        raw_claim(*folder(tmp_path)), base_dir=tmp_path)
    assert result.processing_status == ProcessingStatus.COMPLETED
    assert result.evidence_store.evidences == [] and result.evidence_count == 0
    assert "no_evidence" in codes(result.warnings)
    validate_evidence_store(result.evidence_store)  # an empty store is still schema-valid


def test_form_extraction_failure_keeps_document_evidence(tmp_path, policies, settings):
    extractors = [failing("form_policy_extraction"), Extractor("document_extraction", document.run)]
    result = orchestrator(policies, settings, tmp_path, extractors=extractors).process_claim(
        raw_claim(*folder(tmp_path)), base_dir=tmp_path)
    assert result.processing_status == ProcessingStatus.PARTIAL and result.ok
    assert result.step("form_policy_extraction").status == StepStatus.FAILED
    assert "ev-pdf-estimate-amount" in result.evidence_store.ids()
    assert not any(i.startswith("ev-form") for i in result.evidence_store.ids())
    [error] = result.errors
    assert (error.source, error.code) == ("form_policy_extraction", "step_failed")
    assert "RuntimeError: component crashed" in error.message
    assert ErrorState.EXTRACTION_FAILED in result.error_states


def test_document_extraction_failure_keeps_form_evidence(tmp_path, policies, settings):
    extractors = [Extractor("form_policy_extraction", form_policy.run), failing("document_extraction", "disk error")]
    result = orchestrator(policies, settings, tmp_path, extractors=extractors).process_claim(
        raw_claim(*folder(tmp_path)), base_dir=tmp_path)
    assert result.processing_status == ProcessingStatus.PARTIAL
    assert "ev-form-incident-date" in result.evidence_store.ids()
    [gap] = result.missing_information
    assert gap.item == "repair_estimate" and "document extraction failed" in gap.reason


def test_separate_form_and_policy_extractors(tmp_path, policies, settings):
    extractors = [fake("form_extraction", ev("ev-form-a")), failing("policy_extraction"),
                  fake("document_extraction", ev("ev-pdf-b"))]
    result = orchestrator(policies, settings, tmp_path, extractors=extractors).process_claim(
        raw_claim(*folder(tmp_path)), base_dir=tmp_path)
    assert result.processing_status == ProcessingStatus.PARTIAL
    assert [e.evidence_id for e in result.evidence_store.evidences] == ["ev-form-a", "ev-pdf-b"]


def test_extractors_run_concurrently_and_are_recorded_in_declaration_order(tmp_path, policies, settings):
    barrier = threading.Barrier(3, timeout=10)  # passes only if all three extractors run at the same time
    finished = []

    def concurrent(name, evidence_id, delay):
        def run(intake):
            barrier.wait()
            time.sleep(delay)  # the first declared extractor finishes last
            finished.append(name)
            return [ev(evidence_id)]
        return Extractor(name, run)

    extractors = [concurrent("form_policy_extraction", "ev-form-a", 0.2), concurrent("estimate_extraction",
                                                                                      "ev-form-b", 0.1)]
    result = orchestrator(policies, settings, tmp_path, extractors=extractors,
                          image_extractor=concurrent("photo_extraction", "ev-form-c", 0.0)).process_claim(
        raw_claim(*folder(tmp_path)), base_dir=tmp_path)
    assert finished == ["photo_extraction", "estimate_extraction", "form_policy_extraction"]
    assert result.processing_status == ProcessingStatus.COMPLETED, result.errors
    assert [e.evidence_id for e in result.evidence_store.evidences] == ["ev-form-a", "ev-form-b", "ev-form-c"]
    assert step_names(result)[1:4] == ["form_policy_extraction", "estimate_extraction", "photo_extraction"]


def test_pdf_engine_steps_never_overlap(tmp_path, policies, settings):
    active, overlaps = [], []

    def exclusive(name, evidence_id):
        def run(intake):
            active.append(name)
            overlaps.append(len(active))
            time.sleep(0.05)
            active.remove(name)
            return [ev(evidence_id)]
        return Extractor(name, run)

    result = orchestrator(policies, settings, tmp_path, extractors=[exclusive("document_extraction", "ev-form-a")],
                          image_extractor=exclusive("image_analysis", "ev-form-b")).process_claim(
        raw_claim(*folder(tmp_path)), base_dir=tmp_path)
    assert overlaps == [1, 1]
    assert [e.evidence_id for e in result.evidence_store.evidences] == ["ev-form-a", "ev-form-b"]


def test_extractor_returning_wrong_type_is_a_failure(tmp_path, policies, settings):
    bad = Extractor("document_extraction", lambda intake: {"not": "a list"})
    result = orchestrator(policies, settings, tmp_path, extractors=[bad]).process_claim(
        raw_claim(*folder(tmp_path)), base_dir=tmp_path)
    assert result.step("document_extraction").status == StepStatus.FAILED
    assert "expected list[Evidence]" in result.errors[0].message


# --- C. EvidenceStore assembly ------------------------------------------------------------------


@pytest.mark.parametrize("count", [1, 3])
def test_assembly_preserves_order_ids_and_sources(tmp_path, policies, settings, count):
    evidences = [ev(f"ev-form-fact-{n}", source_ref=f"claim.json#/f{n}", value=n) for n in range(count)]
    result = orchestrator(policies, settings, tmp_path, extractors=[fake("form_extraction", *evidences)]).process_claim(
        raw_claim(*folder(tmp_path)), base_dir=tmp_path)
    assert result.evidence_store.evidences == evidences
    assert result.evidence_count == count


def test_evidence_from_several_components_in_step_order(synthetic):
    store = synthetic["CLM-SYN-001"].evidence_store
    sources = [e.source_type for e in store.evidences]
    assert sources.index("pdf") > max(i for i, s in enumerate(sources) if s == "form")
    assert len(store.evidences) == 17


def test_each_claim_gets_its_own_store(tmp_path, policies, settings):
    tagging = Extractor("form_extraction", lambda intake: [ev("ev-form-owner", source_ref=f"{intake.claim_id}#owner")])
    folder(tmp_path)
    path = tmp_path / "claims.json"
    path.write_text(json.dumps([raw_claim("photo.svg", "estimate.txt", claim_id=f"CLM-{c}") for c in "XY"]),
                    encoding="utf-8")
    results = orchestrator(policies, settings, tmp_path, extractors=[tagging]).process_file(path)
    for result in results:
        assert result.evidence_store.claim_id == result.claim_id
        assert [e.source_ref for e in result.evidence_store.evidences] == [f"{result.claim_id}#owner"]


def test_duplicate_evidence_ids_are_reported_not_fixed(tmp_path, policies, settings):
    extractors = [fake("form_extraction", ev("ev-form-x", source_ref="a")),
                  fake("document_extraction", ev("ev-form-x", source_ref="b"))]
    result = orchestrator(policies, settings, tmp_path, extractors=extractors).process_claim(
        raw_claim(*folder(tmp_path)), base_dir=tmp_path)
    assert result.processing_status == ProcessingStatus.STORE_INVALID
    assert result.evidence_store is None and not result.ok
    assert result.step("model_validation").status == StepStatus.FAILED
    assert result.step("schema_validation").status == StepStatus.OK  # the schema has no uniqueness rule
    assert any("duplicate evidence_id(s): ev-form-x" in e.message for e in result.errors)
    assert [e["source_ref"] for e in result.rejected_store["evidences"]] == ["a", "b"]  # nothing removed or renamed


def test_provisional_fraud_and_consistency_blocks(synthetic):
    for result in synthetic.values():
        store = result.evidence_store
        assert store.fraud.score == 0.0 and store.fraud.signals == [FRAUD_NOT_ASSESSED]
        assert store.consistency.status == "ambiguous" and store.consistency.issues == [CONSISTENCY_NOT_ASSESSED]
        assert is_provisional(store) and result.analysis_complete is False
        validate_evidence_store(store.to_json_dict())


def test_intake_claim_id_mismatch_is_rejected(tmp_path, policies, settings):
    def lying_intake(raw, **kwargs):
        real = intake_claim(raw, **kwargs)
        return real.model_copy(update={"claim_id": "CLM-OTHER"})

    result = orchestrator(policies, settings, tmp_path, intake=lying_intake).process_claim(
        raw_claim(*folder(tmp_path)), base_dir=tmp_path)
    assert result.processing_status == ProcessingStatus.STORE_INVALID
    assert "claim_id_mismatch" in codes(result.errors)


# --- D. Validation --------------------------------------------------------------------------------


def valid_store_dict():
    return {"claim_id": "CLM-V", "domain": "auto",
            "evidences": [{"evidence_id": "ev-form-a", "source_type": "form", "claim": "A fact.", "confidence": 1}],
            "fraud": {"score": 0.0, "signals": [FRAUD_NOT_ASSESSED]},
            "consistency": {"status": "ambiguous", "issues": [CONSISTENCY_NOT_ASSESSED]}}


def test_valid_store_passes_both_checks():
    assert check_model(valid_store_dict()).errors == [] and check_schema(valid_store_dict()) == []


@pytest.mark.parametrize(
    "mutate, schema_fragment, model_fragment",
    [
        (lambda d: d.pop("fraud"), "'fraud' is a required property", "fraud: Field required"),
        (lambda d: d["evidences"][0].update(confidence="high"), "$.evidences[0].confidence", "evidences.0.confidence"),
        (lambda d: d["evidences"][0].update(confidence=1.5), "1.5 is greater than the maximum", "evidences.0.confidence"),
        (lambda d: d["fraud"].update(score=2), "$.fraud.score", "fraud.score"),
        (lambda d: d["consistency"].update(status="fine"), "$.consistency.status", "consistency.status"),
        (lambda d: d.update(claim_id=42), "$.claim_id", "claim_id"),
    ],
)
def test_invalid_stores_are_reported_by_both_checks(mutate, schema_fragment, model_fragment):
    data = valid_store_dict()
    mutate(data)
    assert any(schema_fragment in e for e in check_schema(data))
    assert any(e.startswith(model_fragment) for e in check_model(data).errors)


def test_invalid_evidence_gives_structured_errors(tmp_path, policies, settings):
    broken = Evidence.model_construct(evidence_id="ev-form-bad", source_type=SourceType.FORM, claim="x", confidence=1.5,
                                      source_ref=None, attributes=None)
    result = orchestrator(policies, settings, tmp_path, extractors=[fake("form_extraction", broken)]).process_claim(
        raw_claim(*folder(tmp_path)), base_dir=tmp_path)
    assert result.processing_status == ProcessingStatus.STORE_INVALID
    sources = {e.source for e in result.errors}
    assert sources == {"model_validation", "schema_validation"}
    assert all(e.code in ("model_validation", "schema_validation") for e in result.errors)


# --- E. Failures and logging -------------------------------------------------------------------------


def test_steps_are_recorded_in_order_with_durations(synthetic):
    result = synthetic["CLM-SYN-001"]
    assert step_names(result) == NORMAL_STEPS
    assert all(s.duration_ms >= 0 for s in result.steps)
    image = result.step("image_analysis")
    assert image.status == StepStatus.SKIPPED and image.message.startswith(IMAGE_AGENT_SKIPPED)
    assert [s.status for s in result.steps if s.name != "image_analysis"] == [StepStatus.OK] * 8


def test_image_step_is_visible_and_invents_nothing(synthetic):
    result = synthetic["CLM-SYN-001"]
    assert "image_analysis_skipped" in codes(result.warnings)
    assert not any(e.source_type == "image" for e in result.evidence_store.evidences)
    assert [a.kind for a in result.attachments] == ["image", "document"]  # image attachments still reported
    assert result.intake.usable_attachments()  # the full intake stays available in memory


def test_image_agent_can_be_plugged_in(tmp_path, policies, settings):
    image = Extractor("image_analysis", lambda intake: [Evidence(
        evidence_id="ev-image-left-side-damage", source_type="image", source_ref="photo.svg", claim="Damage seen.",
        confidence=0.8)])
    result = orchestrator(policies, settings, tmp_path, image_extractor=image).process_claim(
        raw_claim(*folder(tmp_path)), base_dir=tmp_path)
    assert result.step("image_analysis").status == StepStatus.OK
    assert "ev-image-left-side-damage" in result.evidence_store.ids()


def test_intake_warnings_are_preserved():
    [result] = process_file(SAMPLE_FILE)
    intake_warnings = [w for w in result.warnings if w.source == "intake"]
    assert codes(intake_warnings) == ["policy_not_in_registry", "incident_type_missing"]


def test_intake_service_crash_is_a_processing_failure(tmp_path, policies, settings):
    def crashing_intake(raw, **kwargs):
        raise ValueError("registry offline")

    result = orchestrator(policies, settings, tmp_path, intake=crashing_intake).process_claim(raw_claim(), base_dir=tmp_path)
    assert result.processing_status == ProcessingStatus.FAILED and result.intake_status is None
    assert result.step("intake").status == StepStatus.FAILED
    assert result.errors[0].message == "ValueError: registry offline"
    assert result.step("store_assembly").status == StepStatus.SKIPPED


def test_ocr_failure_reported_by_the_document_agent(tmp_path, policies, settings, monkeypatch):
    def no_tesseract(*args, **kwargs):
        raise OcrUnavailableError("Tesseract executable not found (install it or set TESSERACT_CMD)")

    monkeypatch.setattr(document, "ocr_image", no_tesseract)
    make_pdf(tmp_path / "scan.pdf", ESTIMATE_TEXT, scanned=True)
    names = folder(tmp_path, estimate=None) + ["scan.pdf"]
    result = orchestrator(policies, settings, tmp_path).process_claim(raw_claim(*names), base_dir=tmp_path)
    assert result.processing_status == ProcessingStatus.COMPLETED  # the agent ran; the document is unreadable
    assert ErrorState.EXTRACTION_FAILED in result.error_states
    warning = next(w for w in result.warnings if w.evidence_id == "ev-pdf-document")
    assert warning.code == "extraction_failed" and "TESSERACT_CMD" in warning.message
    [gap] = result.missing_information
    assert gap.item == "repair_estimate" and "could not be read" in gap.reason


def test_steps_are_logged(caplog, tmp_path, policies, settings):
    with caplog.at_level("INFO", logger="vericlaim.pipeline"):
        orchestrator(policies, settings, tmp_path).process_claim(raw_claim(*folder(tmp_path)), base_dir=tmp_path)
    messages = [r.getMessage() for r in caplog.records]
    assert any("image_analysis: skipped - skipped: image agent not implemented" in m for m in messages)
    assert any("processing completed" in m for m in messages)


def test_processing_is_deterministic(policies, settings):
    def strip_durations(results):
        data = [r.to_json_dict() for r in results]
        for item in data:
            for step in item["steps"]:
                step["duration_ms"] = 0
        return data

    orch = Orchestrator(policies=policies, settings=settings)
    assert strip_durations(orch.process_file(CLAIMS_FILE)) == strip_durations(orch.process_file(CLAIMS_FILE))


def test_runs_offline(policies, settings, monkeypatch):
    def no_network(*args, **kwargs):
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket, "socket", no_network)
    monkeypatch.setattr(socket, "create_connection", no_network)
    results = Orchestrator(policies=policies, settings=settings).process_file(CLAIMS_FILE)
    assert all(r.ok for r in results)


# --- F. Missing information -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "content, name, item, reason",
    [
        ("Bonjour, ceci est une lettre.", "letter.txt", "repair_estimate", "not recognised as a repair estimate"),
        (b"%PDF-1.7\nbroken body", "broken.pdf", "repair_estimate", "could not be read"),
        (ESTIMATE_TEXT.replace("Montant total TTC: 1850 EUR\n", ""), "estimate.txt", "repair_estimate.amount",
         "'Montant total TTC' could not be extracted"),
    ],
)
def test_unusable_estimate_is_missing_information(tmp_path, policies, settings, content, name, item, reason):
    names = folder(tmp_path, estimate=content, estimate_name=name)
    result = orchestrator(policies, settings, tmp_path).process_claim(raw_claim(*names), base_dir=tmp_path)
    assert result.intake_status == IntakeStatus.VALID  # intake accepted the document as the estimate
    [gap] = result.missing_information
    assert gap.item == item and reason in gap.reason and gap.evidence_ids
    assert all(i in result.evidence_store.ids() for i in gap.evidence_ids)  # points at real evidence, invents none


def test_estimate_not_required_is_not_missing(tmp_path, policies, settings):
    names = folder(tmp_path, photo=False, estimate="Bonjour, ceci est une lettre.")
    result = orchestrator(policies, settings, tmp_path).process_claim(
        raw_claim(*names, incident_type="mechanical_failure"), base_dir=tmp_path)
    assert result.missing_information == []


# --- G. Outputs and CLI -----------------------------------------------------------------------------------


def test_outputs_for_several_claims(tmp_path, synthetic):
    runs = tmp_path / "runs"
    outputs = save_results(list(synthetic.values()), runs)
    assert sorted(p.name for p in runs.iterdir()) == sorted(synthetic)
    for output in outputs:
        store = load_evidence_store(output.evidence_store)
        result = json.loads(output.result.read_text(encoding="utf-8"))
        assert result["claim_id"] == store.claim_id == output.directory.name
        assert result["analysis_complete"] is False and result["evidence_store"]["claim_id"] == store.claim_id
        assert result["steps"][-1]["name"] == "output_persistence" and result["steps"][-1]["status"] == "ok"
        assert "intake" not in result


@pytest.mark.parametrize("decisions", [(), ("decision.json", "decision.rejected.json")])
def test_invalid_store_is_not_written_and_stale_outputs_are_removed(tmp_path, policies, settings, decisions):
    runs = tmp_path / "runs"
    names = folder(tmp_path)
    good = orchestrator(policies, settings, tmp_path).process_claim(raw_claim(*names), base_dir=tmp_path)
    previous = save_result(good, runs)
    assert previous.evidence_store.exists()
    for filename in decisions:
        (previous.directory / filename).write_text("{}", encoding="utf-8")
    bad = orchestrator(policies, settings, tmp_path, extractors=[fake("a", ev("ev-form-x")), fake("b", ev("ev-form-x"))]
                       ).process_claim(raw_claim(*names), base_dir=tmp_path)
    paths = save_result(bad, runs)
    assert paths.evidence_store is None and not previous.evidence_store.exists()
    assert all(not (paths.directory / filename).exists() for filename in decisions)
    saved = json.loads(paths.result.read_text(encoding="utf-8"))
    assert saved["processing_status"] == "store_invalid" and saved["rejected_store"]["evidences"]


def test_existing_outputs_are_replaced(tmp_path, synthetic):
    runs = tmp_path / "runs"
    (runs / "CLM-SYN-001").mkdir(parents=True)
    (runs / "CLM-SYN-001" / "result.json").write_text("old", encoding="utf-8")
    save_result(synthetic["CLM-SYN-001"].model_copy(deep=True), runs)
    assert json.loads((runs / "CLM-SYN-001" / "result.json").read_text(encoding="utf-8"))["claim_id"] == "CLM-SYN-001"
    assert not list((runs / "CLM-SYN-001").glob("*.tmp"))


def test_output_folder_names_are_safe_and_unique(tmp_path, synthetic):
    base = synthetic["CLM-SYN-001"]
    unsafe = base.model_copy(update={"claim_id": "../../etc"}, deep=True)  # model_copy skips validation
    no_id = base.model_copy(update={"claim_id": None}, deep=True)
    outputs = save_results([base, base.model_copy(deep=True), unsafe, no_id], tmp_path / "runs")
    names = [o.directory.name for o in outputs]
    assert names[:2] == ["CLM-SYN-001", "CLM-SYN-001-2"]
    assert names[2] == "etc" and names[3].startswith("unidentified-")
    assert all(o.directory.parent == (tmp_path / "runs").resolve() for o in outputs)


def test_write_failure_is_reported(tmp_path, synthetic):
    blocker = tmp_path / "runs"
    blocker.write_text("a file, not a folder", encoding="utf-8")
    with pytest.raises(OutputError):
        save_result(synthetic["CLM-SYN-001"].model_copy(deep=True), blocker)
    [outcome] = save_results([synthetic["CLM-SYN-002"].model_copy(deep=True)], blocker)
    assert isinstance(outcome, OutputError)


def test_cli_extract_only_processes_and_saves(tmp_path, capsys):
    code = cli_main([str(CLAIMS_FILE), "--extract-only", "--runs-dir", str(tmp_path / "runs")])
    out = capsys.readouterr().out
    assert code == 0 and "4/4 claim(s) processed" in out and "analysis_complete=false" in out
    assert sorted(p.name for p in (tmp_path / "runs").iterdir()) == [f"CLM-SYN-00{n}" for n in range(1, 5)]
    assert not list((tmp_path / "runs").glob("*/decision*.json"))


def test_cli_accepts_attachments_under_allowed_root(tmp_path, monkeypatch):
    monkeypatch.setenv("VERICLAIM_EMBEDDING_MODEL", "none")
    claims = tmp_path / "claim.json"
    claims.write_text(json.dumps(raw_claim(*folder(tmp_path))), encoding="utf-8")
    runs = tmp_path / "runs"

    assert cli_main([str(claims), "--allowed-root", str(tmp_path), "--runs-dir", str(runs)]) == 0
    store = load_evidence_store(runs / "CLM-T-001" / "evidence-store.json")
    amount = store.get("ev-pdf-estimate-amount")
    assert amount is not None and amount.attributes["amount_eur"] == 1850.0


def test_cli_setup_error(tmp_path, capsys):
    assert cli_main([str(CLAIMS_FILE), "--policies", str(tmp_path / "missing.json"), "--no-save"]) == 2
    assert "setup error" in capsys.readouterr().err


def test_cli_as_module_offline(tmp_path):
    env = {k: v for k, v in os.environ.items() if k not in ("LLM_API_KEY", "LLM_MODEL")}
    env["VERICLAIM_EMBEDDING_MODEL"] = "none"
    proc = subprocess.run([sys.executable, "-m", "vericlaim.pipeline", str(SAMPLE_FILE), "--runs-dir",
                           str(tmp_path / "runs")], cwd=REPO_ROOT, env=env, capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stderr
    run = tmp_path / "runs" / "CLM-DEMO-001"
    assert "CLM-DEMO-001" in proc.stdout and (run / "evidence-store.json").exists() and (run / "decision.json").exists()


# --- H. Synthetic claims ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "claim_id, intake_status, evidences, missing, intake_warnings",
    [
        ("CLM-SYN-001", "valid", 17, [], []),
        ("CLM-SYN-002", "valid_with_gaps", 12, ["repair_estimate"], ["missing_evidence"]),
        ("CLM-SYN-003", "valid", 17, [], []),
        ("CLM-SYN-004", "valid", 17, [], ["no_evidence_rules"]),
    ],
)
def test_synthetic_claims(synthetic, policies, claim_id, intake_status, evidences, missing, intake_warnings):
    result = synthetic[claim_id]
    assert result.intake_status == intake_status and result.processing_status == ProcessingStatus.COMPLETED
    assert result.evidence_count == evidences == len(result.evidence_store.evidences)
    assert [m.item for m in result.missing_information] == missing
    assert codes([w for w in result.warnings if w.source == "intake"]) == intake_warnings
    assert result.errors == []
    validate_evidence_store(result.evidence_store.to_json_dict())
    # The orchestrator adds nothing and drops nothing: the store holds exactly what the agents produced.
    intake = next(i for i in intake_file(CLAIMS_FILE, policies=policies) if i.claim_id == claim_id)
    assert result.evidence_store.evidences == form_policy.run(intake) + document.run(intake)


# --- I. Demo sample claim ------------------------------------------------------------------------------------


def test_demo_claim_matches_golden_form_and_document_facts():
    [result] = process_file(SAMPLE_FILE)
    assert result.claim_id == "CLM-DEMO-001" and result.processing_status == ProcessingStatus.COMPLETED
    store = result.evidence_store
    golden = {e["evidence_id"]: e for e in json.loads(GOLDEN.read_text(encoding="utf-8"))["evidences"]}
    compared = [g for g in golden.values() if g["source_type"] in ("form", "pdf")]
    assert {g["evidence_id"] for g in compared} == {"ev-form-incident-date", "ev-pdf-estimate-amount"}
    for expected in compared:
        actual = store.get(expected["evidence_id"])
        assert actual is not None, expected["evidence_id"]
        assert (actual.source_type, actual.confidence) == (expected["source_type"], expected["confidence"])
        assert all(actual.attributes[k] == v for k, v in expected["attributes"].items())
    assert store.get("ev-pdf-estimate-amount").source_ref == golden["ev-pdf-estimate-amount"]["source_ref"]
    assert not any(i.startswith("ev-image") for i in store.ids())  # not produced yet, so not invented


def test_process_claim_wrapper_with_sample_dict():
    raw = json.loads(SAMPLE_FILE.read_text(encoding="utf-8"))
    result = process_claim(raw, base_dir=SAMPLE_DIR, source_ref="upload")
    assert result.processing_status == ProcessingStatus.COMPLETED and result.source_ref == "upload"
    assert len(result.evidence_store.evidences) == 16


def test_save_results_avoids_suffix_collision(tmp_path):
    from vericlaim.models.intake import IntakeStatus
    from vericlaim.models.processing import ProcessingIssue, ProcessingResult, ProcessingStatus
    from vericlaim.pipeline.output import save_results

    results = [
        ProcessingResult(
            claim_id=cid, source_ref=f"{cid}.json", intake_status=IntakeStatus.INVALID_INPUT,
            processing_status=ProcessingStatus.INVALID_INPUT,
            errors=[ProcessingIssue(source="intake", code="malformed_file", message="test")],
        )
        for cid in ("audit-a", "audit-a", "audit-a-2")
    ]
    saved = save_results(results, tmp_path)
    dirs = [item.directory.name for item in saved]
    assert dirs == ["audit-a", "audit-a-2", "audit-a-2-2"]
    assert len(set(dirs)) == 3
