"""Tests proving blind arbiter isolation from raw files and 3-level citation rejection."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from vericlaim.agents.arbiter import arbitrate
from vericlaim.config import Settings
from vericlaim.fraud.fraud_aggregator import evaluate_fraud
from vericlaim.orchestrator import ClaimOrchestrator, load_synthetic_cases
from vericlaim.rag.contract_rag import ContractRAG
from vericlaim.schemas import ClaimInput, ErrorState
from vericlaim.validation.citations import validate_citations


async def test_blind_arbiter_runs_with_raw_files_deleted() -> None:
    """Prove downstream RAG, fraud, and arbiter succeed even after raw files on disk are deleted."""
    settings = Settings.from_env()
    orchestrator = ClaimOrchestrator(settings)
    cases = load_synthetic_cases(settings.repo_root)
    base_claim, base_pol = next((c, p) for c, p in cases if c.claim_id == "CLM-SYN-001")

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        svg_src = Path(base_claim.base_dir) / "../sample-claim/damage-left-side.svg"
        txt_src = Path(base_claim.base_dir) / "../sample-claim/repair-estimate.txt"
        (tmp_dir / "damage-left-side.svg").write_text(svg_src.read_text(encoding="utf-8"), encoding="utf-8")
        (tmp_dir / "repair-estimate.txt").write_text(txt_src.read_text(encoding="utf-8"), encoding="utf-8")

        c = ClaimInput.model_validate(
            {
                **base_claim.model_dump(mode="json"),
                "base_dir": str(tmp_dir),
                "attachments": ["damage-left-side.svg", "repair-estimate.txt"],
            }
        )
        initial_res = await orchestrator.process_claim(c, base_pol)
        store_only = initial_res.evidence_store

        # Permanently delete all raw attachment files from disk
        shutil.rmtree(tmp_dir)
        assert not tmp_dir.exists()

        # Run downstream Fraud + ContractRAG + Blind Arbiter with ONLY EvidenceStore
        rag = ContractRAG(settings.default_contract_path)
        fraud = evaluate_fraud(store_only, settings.fraud_model_path)
        clauses = rag.retrieve(store_only)
        blind_decision = arbitrate(store_only, clauses, fraud, [])

        assert blind_decision.decision == "covered"
        assert blind_decision.eligible_amount_eur == 1550.0
        assert "C-01" in blind_decision.citations and "C-05" in blind_decision.citations


async def test_citation_validator_rejects_hallucinated_ids() -> None:
    settings = Settings.from_env()
    orchestrator = ClaimOrchestrator(settings)
    cases = load_synthetic_cases(settings.repo_root)
    claim, pol = next((c, p) for c, p in cases if c.claim_id == "CLM-SYN-001")

    res = await orchestrator.process_claim(claim, pol, inject_bad_citation=True)
    assert ErrorState.CITATION_INVALID in res.error_states
    assert res.route == "human_review"
    assert res.decision == "undetermined"
    assert "ev-hallucinated-999" not in res.citations

    # Direct unit test of validate_citations on unknown clause ID
    res.citations.append("C-99")
    report = validate_citations(res, res.evidence_store, {"C-01", "C-02", "C-03", "C-04", "C-05"})
    assert not report.valid
    assert not report.level1_ok
    assert "C-99" in report.invalid_ids
