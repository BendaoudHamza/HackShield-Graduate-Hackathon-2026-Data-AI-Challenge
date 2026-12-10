"""Tests for EvidenceStore JSON Schema compliance and CLM-DEMO-001."""

from __future__ import annotations

import json
from pathlib import Path

from vericlaim.config import Settings
from vericlaim.orchestrator import ClaimOrchestrator, load_synthetic_cases
from vericlaim.schemas import EvidenceStore


async def test_sample_claim_matches_schema_and_expected_structure() -> None:
    settings = Settings.from_env()
    orchestrator = ClaimOrchestrator(settings)
    cases = load_synthetic_cases(settings.repo_root)
    demo_claim, demo_pol = next((c, p) for c, p in cases if c.claim_id == "CLM-DEMO-001")

    result = await orchestrator.process_claim(demo_claim, demo_pol)

    # Validate against official JSON Schema
    result.evidence_store.validate_against_json_schema(settings.evidence_schema_path)

    # Compare key evidence extractions against expected-evidence-store.json
    expected_path = settings.repo_root / "data" / "sample-claim" / "expected-evidence-store.json"
    expected = EvidenceStore.model_validate(json.loads(expected_path.read_text(encoding="utf-8")))
    assert result.claim_id == expected.claim_id
    assert result.evidence_store.consistency.status == "consistent"
    assert result.decision == "covered"
    assert result.route == "automatic"
    assert result.eligible_amount_eur == 1550.0
    assert result.citation_validation is not None and result.citation_validation.valid

    # Verify SVG zones were distinguished accurately (damaged left door vs clear front/rear)
    img_evs = {e.evidence_id: e for e in result.evidence_store.find_by_type("image")}
    assert img_evs["ev-image-damage-left-side"].attributes["severity"] == "moderate"
    assert img_evs["ev-image-damage-front-bumper"].attributes["severity"] == "none"
    assert img_evs["ev-image-damage-rear-view"].attributes["severity"] == "none"
