import asyncio
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from eval import run_perturbations as rp
from vericlaim.orchestrator import process_claim

DATA = Path(__file__).resolve().parent.parent / "data"
DEV = DATA / "synthetic-dataset"


@pytest.fixture(autouse=True)
def mock_env(monkeypatch):
    monkeypatch.setenv("VERICLAIM_MOCK", "1")


def _digest(folder: Path) -> str:
    return hashlib.sha256(b"".join(p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file())).hexdigest()


def test_real_pipeline_passes_and_repo_untouched():
    before = _digest(DEV), _digest(DATA / "sample-claim")
    runs = asyncio.run(rp.run_benchmark(process_claim, DEV))
    s = rp.summarize(runs)
    assert s["robustness"] == 1 and s["crashes"] == 0 and s["failed_runs"] == []
    assert set(s["by_perturbation"]) == {p.name for p in rp.PERTURBATIONS}
    assert (_digest(DEV), _digest(DATA / "sample-claim")) == before  # perturbations only touch a temp copy


def test_unsafe_pipeline_is_caught():
    async def always_pay(claim, policy, base):  # ignores every problem
        d = {"route": "automatic", "decision": "covered"}
        store = {"consistency": {"issues": []}, "fraud": {"signals": []}}
        return SimpleNamespace(decision=d, evidence_store=store, status="ok", errors=[])

    s = rp.summarize(asyncio.run(rp.run_benchmark(always_pay, DEV)))
    assert s["robustness"] < 0.3
    for name in ("missing_estimate", "corrupt_image", "missing_field", "inflated_amount"):
        assert s["by_perturbation"][name]["pass_rate"] == 0


def test_crash_is_recorded_not_fatal():
    async def crash(claim, policy, base):
        raise RuntimeError("boom")

    runs = asyncio.run(rp.run_benchmark(crash, DEV))
    assert runs and all(r["status"] == "exception" and not r["passed"] for r in runs)


def test_perturbations_do_what_they_say(tmp_path):
    claim = next(c for c in json.loads((DEV / "claims.json").read_text()) if c["claim_id"] == "CLM-SYN-001")
    policy = next(p for p in json.loads((DEV / "policies.json").read_text()) if p["policy_id"] == claim["policy_id"])
    base = tmp_path / "synthetic-dataset"
    base.mkdir()
    (tmp_path / "sample-claim").symlink_to(DATA / "sample-claim")

    c = json.loads(json.dumps(claim))
    assert rp.inflated_amount(c, policy, base) and c["estimated_amount_eur"] == 3700  # 2 x 1850 estimate
    c = json.loads(json.dumps(claim))
    assert rp.date_before_policy(c, policy, base) and c["incident"]["date"] == "2025-12-02"
    c = json.loads(json.dumps(claim))
    assert rp.estimate_before_incident(c, policy, base)
    assert "Date du devis: 2026-11-12" in (base / c["attachments"][1]).read_text()
    c = json.loads(json.dumps(claim))
    assert rp.missing_image(c, policy, base) and rp._images(c) == []
    mech = json.loads(json.dumps(claim))
    mech["incident"]["type"] = "mechanical_failure"
    assert not rp.date_before_policy(mech, policy, base)  # contradictions only apply to collisions


@pytest.mark.parametrize("error,stage", [
    ("low_quality: bad.png: unreadable (OSError)", "image_agent"),
    ("extraction_failed: EST-TST-001.txt: fields not found: amount", "estimate_agent"),
    ("extraction_failed: contract retrieval: no clauses", "contract_retrieval"),
    ("invalid_input: claim.incident.date: Field required", "input_validation"),
    ("citation_invalid: ev-invented", "arbiter"),
])
def test_agent_of(error, stage):
    assert rp.agent_of(error) == stage
