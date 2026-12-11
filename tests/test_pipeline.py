"""End-to-end pipeline tests on the synthetic claim pack."""

from pathlib import Path

import pytest
from support import synthetic_folder

from vericlaim.config import Settings
from vericlaim.ingest.policy import PolicyBook
from vericlaim.persistence import RunStore
from vericlaim.pipeline import Pipeline
from vericlaim.reasoning.clauses import load_clause_registry


@pytest.fixture(scope="module")
def pipeline(tmp_path_factory, synthetic_dir):
    var_dir = tmp_path_factory.mktemp("var")
    registry = load_clause_registry(
        synthetic_dir / "contracts" / "auto-policy-synthetic.md"
    )
    book = PolicyBook.from_json(synthetic_dir / "policies.json")
    return Pipeline(registry, book, Settings(var_dir=var_dir))


def _run(pipeline, synthetic_dir, claim_id):
    return pipeline.run_sync(synthetic_folder(synthetic_dir, claim_id))


def test_pipeline_covered_case(pipeline, synthetic_dir):
    result = _run(pipeline, synthetic_dir, "CLM-SYN-001")
    decision = result.decision

    assert decision.decision.value == "covered"
    assert decision.route.value == "automatic"
    assert decision.eligible_amount_eur == 1550.0
    assert {"C-01", "C-05"}.issubset(set(decision.citations))
    assert decision.needs_human_review is False
    assert decision.letter is not None
    assert decision.decision_basis == "deterministic_fallback"
    assert "total" in result.timings_ms


def test_pipeline_missing_evidence_case(pipeline, synthetic_dir):
    result = _run(pipeline, synthetic_dir, "CLM-SYN-002")
    decision = result.decision

    assert decision.decision.value == "undetermined"
    assert decision.route.value == "human_review"
    assert "C-03" in decision.citations
    assert decision.needs_human_review is True


def test_pipeline_fraud_case(pipeline, synthetic_dir):
    result = _run(pipeline, synthetic_dir, "CLM-SYN-003")
    decision = result.decision

    assert decision.decision.value == "undetermined"
    assert decision.route.value == "fraud_review"
    assert {"C-01", "C-04"}.issubset(set(decision.citations))
    assert decision.fraud_score > 0.6
    assert {signal.signal_id for signal in decision.fraud_signals} >= {
        "amount_mismatch",
        "severity_amount_mismatch",
        "unverified_circumstances",
    }


def test_pipeline_excluded_case(pipeline, synthetic_dir):
    result = _run(pipeline, synthetic_dir, "CLM-SYN-004")
    decision = result.decision

    assert decision.decision.value == "not_covered"
    assert decision.route.value == "automatic"
    assert "C-02" in decision.citations
    assert decision.eligible_amount_eur is None


def test_pipeline_stores_evidence_and_consistency(pipeline, synthetic_dir):
    result = _run(pipeline, synthetic_dir, "CLM-SYN-003")

    assert result.store is not None
    assert result.store.consistency.status.value == "inconsistent"
    assert result.store.fraud.score == pytest.approx(0.6439, abs=1e-4)


def test_pipeline_records_run(pipeline, synthetic_dir):
    var_dir = pipeline.settings.var_dir
    before = RunStore(var_dir / "vericlaim.db").count()

    _run(pipeline, synthetic_dir, "CLM-SYN-001")

    after = RunStore(var_dir / "vericlaim.db").count()
    assert after == before + 1
    log_path = var_dir / "logs" / "CLM-SYN-001.jsonl"
    assert log_path.is_file()
    assert len(log_path.read_text(encoding="utf-8").strip().splitlines()) >= 1


def test_pipeline_handles_unreadable_folder(pipeline, tmp_path):
    result = pipeline.run_sync(tmp_path)

    assert result.decision.decision.value == "undetermined"
    assert result.decision.route.value == "human_review"
    assert result.decision.decision_basis == "invalid_input"
    assert result.decision.needs_human_review is True


def test_pipeline_runs_from_a_claim_folder_object(pipeline, sample_claim_dir):
    from support import build_store  # noqa: F401  (import kept local for clarity)
    from vericlaim.ingest.loader import load_claim_folder

    folder = load_claim_folder(sample_claim_dir)

    result = pipeline.run_sync(folder)

    assert result.decision.claim_id == "CLM-DEMO-001"
    assert result.decision.eligible_amount_eur == 1550.0


def test_pipeline_handles_scanned_estimate(tmp_path, pipeline):
    pytest.importorskip("rapidocr_onnxruntime")
    import json

    from PIL import Image, ImageDraw, ImageFont

    scan = tmp_path / "scan.png"
    image = Image.new("RGB", (900, 300), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 34
    )
    draw.text((30, 40), "DEVIS DE REPARATION", font=font, fill="black")
    draw.text((30, 110), "Montant total TTC: 1850 EUR", font=font, fill="black")
    draw.text((30, 180), "Date du devis: 2026-11-18", font=font, fill="black")
    image.save(scan)
    payload = {
        "claim_id": "CLM-SCAN-001",
        "incident": {
            "date": "2026-11-17",
            "description": "Collision laterale.",
            "estimated_amount_eur": 1850,
        },
        "policy": {"policy_id": "POL-SCAN", "deductible_eur": 300},
        "attachments": [{"type": "image", "path": "scan.png"}],
    }
    (tmp_path / "claim.json").write_text(json.dumps(payload), encoding="utf-8")

    result = pipeline.run_sync(tmp_path)

    assert result.decision.decision.value == "covered"
    assert result.decision.eligible_amount_eur == 1550.0
    assert result.store is not None
    amount = result.store.get("ev-pdf-estimate-amount")
    assert amount is not None
    assert amount.attributes["amount_eur"] == 1850


def test_pipeline_processes_voice_statement(pipeline, repo_root):
    pytest.importorskip("faster_whisper")
    voice_claim = repo_root / "data" / "sample-voice-claim"

    result = pipeline.run_sync(voice_claim)

    assert result.decision.decision.value == "covered"
    assert result.decision.eligible_amount_eur == 1550.0
    assert result.store is not None
    assert "ev-audio-transcript" in result.store.evidence_ids()
    assert "ev-audio-zone" in result.store.evidence_ids()
