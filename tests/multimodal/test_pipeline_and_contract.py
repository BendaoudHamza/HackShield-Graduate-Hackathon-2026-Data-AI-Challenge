"""Pipeline, security and contract tests, plus an evaluation-only comparison
with the official expected evidence (expected files are read ONLY here)."""

from __future__ import annotations

import asyncio
import json
import time

import jsonschema
import pytest

from backend.multimodal.agents import DocumentAgent, FormAgent, VisionAgent
from backend.multimodal.common.security import UnsafePathError, resolve_within, sniff
from backend.multimodal.compat import AgentInput, Evidence
from backend.multimodal.contracts import REPO_ROOT, Usage, finalize, validate_against_official_schema
from backend.multimodal.pipeline import DATA_ROOT, build_agent_input, run_claim

from .conftest import SAMPLE, SYNTH

OPENAPI = json.loads((REPO_ROOT / "docs" / "multimodal" / "douaa-contract-1.1.0" / "openapi.json").read_text(encoding="utf-8"))

# vocabulary from INTEGRATION_CONTRACT.md 1.1.0 section 12
ZONES = {"front_bumper", "rear_bumper", "left_front_door", "left_rear_door", "right_front_door", "right_rear_door",
         "hood", "roof", "trunk", "windshield", "other", "unknown"}
SEVERITIES = {"none", "minor", "moderate", "severe", "unknown"}
DAMAGE_TYPES = {"scratch", "dent", "crack", "broken", "deformation", "other", "unknown"}
INCIDENT_TYPES = {"collision", "mechanical_failure", "theft", "glass", "other", "unknown"}
DOC_TYPES = {"repair_estimate", "police_report", "invoice", "other", "unknown"}


def openapi_validator(name: str) -> jsonschema.protocols.Validator:
    schema = {"$ref": f"#/components/schemas/{name}", "components": OPENAPI["components"]}
    return jsonschema.Draft202012Validator(schema)


def _evs(out):
    return {e["evidence_id"]: e for e in out["evidences"]}


@pytest.fixture(scope="module")
def synthetic_outputs():
    forms = json.loads((SYNTH / "claims.json").read_text(encoding="utf-8"))
    return {f["claim_id"]: run_claim(f, SYNTH / "claims.json") for f in forms}


# --- contract 1.1.0 -----------------------------------------------------------------

def test_results_validate_against_douaa_openapi(synthetic_outputs):
    validator = openapi_validator("AgentResult")
    for out in synthetic_outputs.values():
        for res in out["results"]:
            errors = sorted(validator.iter_errors(res), key=str)
            assert not errors, [e.message for e in errors]
            if res["status"] == "failure":
                assert res["errors"], "a failure must carry at least one error"


def test_normalized_attribute_vocabulary(synthetic_outputs):
    for out in synthetic_outputs.values():
        for e in out["evidences"]:
            a = e["attributes"]
            assert a.get("source_id"), e["evidence_id"]
            assert e["source_ref"] and "#" in e["source_ref"]
            assert ":\\" not in e["source_ref"] and "/Users/" not in json.dumps(e)  # no local path leaks
            if "zone" in a:
                assert a["zone"] in ZONES
            if "severity" in a:
                assert a["severity"] in SEVERITIES
            if "damage_type" in a:
                assert a["damage_type"] in DAMAGE_TYPES
            if "incident_type" in a:
                assert a["incident_type"] in INCIDENT_TYPES
            if "document_type" in a:
                assert a["document_type"] in DOC_TYPES
            if "bbox_normalized" in a:
                assert len(a["bbox_normalized"]) == 4 and all(0 <= v <= 1 for v in a["bbox_normalized"])
            for k, v in a.items():
                if k.endswith("_eur"):
                    assert isinstance(v, (int, float)) and v >= 0


def test_all_outputs_respect_official_schema(synthetic_outputs):
    for out in synthetic_outputs.values():
        ids = [e["evidence_id"] for e in out["evidences"]]
        assert len(ids) == len(set(ids)), "evidence ids must be unique"
        for e in out["evidences"]:
            validate_against_official_schema(Evidence(**e))


def test_async_analyze_returns_typed_result_and_does_not_mutate_input(synthetic_forms):
    form = synthetic_forms[0]
    agent_input, _ = build_agent_input(form, SYNTH / "claims.json")
    before = agent_input.model_dump()

    async def run_all():
        return await asyncio.gather(*(a.analyze(agent_input) for a in (FormAgent(), DocumentAgent(), VisionAgent())))

    results = asyncio.run(run_all())
    assert [r.agent_name for r in results] == ["form", "document", "vision"]
    assert all(r.claim_id == form["claim_id"] for r in results)
    assert agent_input.model_dump() == before


def test_agent_never_raises_across_boundary(monkeypatch):
    from backend.multimodal import agents

    def crash(task):
        raise RuntimeError("boom")

    monkeypatch.setattr(agents, "run_vision_agent", crash)
    res = asyncio.run(VisionAgent().analyze(AgentInput(claim_id="X", domain="auto")))
    assert res.status == "failure" and res.errors[0].code == "internal_error"
    assert "boom" not in res.errors[0].message  # no internal detail leaked


# --- facts needed downstream (the decision itself belongs to the arbiter) -------

def test_official_cases_carry_the_facts_needed_downstream(synthetic_outputs):
    s1, s2, s3, s4 = (_evs(synthetic_outputs[f"CLM-SYN-00{i}"]) for i in range(1, 5))
    assert s1["ev-pdf-estimate-amount"]["attributes"]["amount_eur"] == 1850
    assert "ev-image-left-side-damage" in s1
    assert s2["ev-form-attachments"]["attributes"]["repair_document_count"] == 0
    assert "ev-image-front-bumper-clear" in s2
    assert s3["ev-form-declared-amount"]["attributes"]["amount_eur"] == 9800
    assert s3["ev-pdf-estimate-date"]["attributes"]["estimate_date"] < s3["ev-form-incident-date"]["attributes"]["incident_date"]
    assert s4["ev-form-incident-type"]["attributes"]["incident_type"] == "mechanical_failure"


def test_compare_with_expected_evidence_store_eval_only():
    form = json.loads((SAMPLE / "claim.json").read_text(encoding="utf-8"))
    got = _evs(run_claim(form, SAMPLE / "claim.json"))
    expected = json.loads((SAMPLE / "expected-evidence-store.json").read_text(encoding="utf-8"))["evidences"]
    for exp in [e for e in expected if e["source_type"] in {"form", "pdf", "image"}]:
        assert exp["evidence_id"] in got, exp["evidence_id"]
        g = got[exp["evidence_id"]]
        if exp["source_type"] == "pdf":
            assert g["source_ref"] == exp["source_ref"]
        for k, v in exp["attributes"].items():
            if k == "zone":
                continue  # French label in the official example vs contract enum; needs the VLM path
            assert g["attributes"].get(k) == v, (exp["evidence_id"], k)


def test_pipeline_never_reads_expected_files():
    for py in (REPO_ROOT / "backend" / "multimodal").rglob("*.py"):
        text = py.read_text(encoding="utf-8")
        assert "expected-evidence-store" not in text and "expected-results" not in text, py


# --- security ---------------------------------------------------------------------

def test_path_traversal_rejected():
    with pytest.raises(UnsafePathError):
        resolve_within(DATA_ROOT, "../../.env", base=DATA_ROOT / "synthetic-dataset")
    with pytest.raises(UnsafePathError):
        resolve_within(DATA_ROOT, "C:/Windows/win.ini")
    ok = resolve_within(DATA_ROOT, "../sample-claim/claim.json", base=DATA_ROOT / "synthetic-dataset")
    assert ok.name == "claim.json"


def test_malicious_attachment_reference_is_reported():
    form = {"claim_id": "CLM-X", "policy_id": "P", "incident": {"date": "2026-01-01", "type": "collision", "description": "d"},
            "estimated_amount_eur": 10, "attachments": ["../../../../Windows/win.ini", "missing.svg"]}
    out = run_claim(form, SYNTH / "claims.json")
    assert len(out["routing_errors"]) == 2
    assert all(e["code"] == "invalid_input" for e in out["routing_errors"])


@pytest.mark.parametrize("data,suffix,kind", [
    (b"%PDF-1.4 ...", ".txt", "pdf"),
    (b"\x89PNG\r\n\x1a\n....", ".pdf", "png"),
    (b"<svg xmlns='http://www.w3.org/2000/svg'/>", ".svg", "svg"),
    ("Devis: 100 EUR".encode(), ".pdf", "text"),
])
def test_sniff_uses_content_not_extension(data, suffix, kind):
    assert sniff(data, suffix) == kind


def test_invalid_evidence_is_rejected_by_finalize():
    bad = Evidence.model_construct(evidence_id="EV_BAD", source_type="image", source_ref="x#y", claim="c", confidence=2.0, attributes={})
    rep = finalize("vision", "t", "X", [bad], [], Usage(), time.perf_counter())
    assert not rep.result.evidences and rep.result.status == "failure"


def test_evidence_without_provenance_is_rejected():
    no_ref = Evidence(evidence_id="ev-x", source_type="pdf", claim="c", confidence=0.5)
    rep = finalize("document", "t", "X", [no_ref], [], Usage(), time.perf_counter())
    assert not rep.result.evidences and rep.result.errors[0].code == "extraction_failed"


def test_test_suite_cannot_reach_a_paid_api():
    from backend.multimodal.common import llm

    assert not llm.llm_configured("VISION") and not llm.llm_configured("DOCUMENT")
