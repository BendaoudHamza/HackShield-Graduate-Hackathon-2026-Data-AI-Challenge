import asyncio
import json
import shutil
from pathlib import Path

import pytest

from vericlaim import arbiter
from vericlaim.agents.form_agent import zone_of
from vericlaim.models import Decision, EvidenceStore
from vericlaim.orchestrator import process_claim

DEV = Path(__file__).resolve().parent.parent / "data" / "synthetic-dataset"


@pytest.fixture(autouse=True)
def mock_env(monkeypatch):
    monkeypatch.setenv("VERICLAIM_MOCK", "1")


def _load(cid: str) -> tuple[dict, dict]:
    claim = next(c for c in json.loads((DEV / "claims.json").read_text()) if c["claim_id"] == cid)
    policy = next(p for p in json.loads((DEV / "policies.json").read_text()) if p["policy_id"] == claim["policy_id"])
    return claim, policy


def _run(claim: dict, policy: dict, base: Path = DEV):
    return asyncio.run(process_claim(claim, policy, base))


@pytest.mark.parametrize("cid,decision,route,clauses", [
    ("CLM-SYN-001", "covered", "automatic", {"C-01", "C-05"}),
    ("CLM-SYN-002", "undetermined", "human_review", {"C-03"}),
    ("CLM-SYN-003", "undetermined", "fraud_review", {"C-04"}),
    ("CLM-SYN-004", "not_covered", "automatic", {"C-02"}),
])
def test_dev_cases(cid, decision, route, clauses):
    r = _run(*_load(cid))
    d, store = r.decision, EvidenceStore.model_validate(r.evidence_store)
    assert (d.decision, d.route) == (decision, route) and clauses <= set(d.citations)
    assert arbiter.invalid_citations(d, store) == []
    assert any(c.startswith("ev-") for c in d.citations)


def test_deductible_applied():
    assert _run(*_load("CLM-SYN-001")).decision.eligible_amount_eur == 1550  # 1850 - 300


def test_arbiter_is_blind(tmp_path):
    # Build the store, delete every raw file, then decide from the serialized store alone.
    claim, policy = _load("CLM-SYN-001")
    base = tmp_path / "split"
    shutil.copytree(DEV, base)
    shutil.copytree(DEV.parent / "sample-claim", tmp_path / "sample-claim")
    store_json = json.dumps(_run(claim, policy, base).evidence_store)
    shutil.rmtree(tmp_path / "sample-claim")
    d = arbiter.arbitrate(EvidenceStore.model_validate_json(store_json))
    assert (d.decision, d.eligible_amount_eur) == ("covered", 1550)


def test_perturbation_missing_file():
    claim, policy = _load("CLM-SYN-001")
    claim["attachments"] = ["../sample-claim/damage-left-side.svg", "../sample-claim/does-not-exist.txt"]
    r = _run(claim, policy)
    assert r.status == "low_quality" and r.decision.route == "human_review"
    assert "C-03" in r.decision.citations


def test_perturbation_unreadable_image(tmp_path):
    claim, policy = _load("CLM-SYN-001")
    (tmp_path / "bad.png").write_bytes(b"not a png")
    shutil.copy(DEV.parent / "sample-claim" / "repair-estimate.txt", tmp_path)
    claim["attachments"] = ["bad.png", "repair-estimate.txt"]
    r = _run(claim, policy, tmp_path)
    assert r.status == "low_quality" and r.decision.route == "human_review"


def test_perturbation_date_changed():
    claim, policy = _load("CLM-SYN-001")
    claim["incident"]["date"] = "2025-12-01"  # before the policy start
    r = _run(claim, policy)
    assert r.decision.route == "fraud_review" and r.decision.fraud_signals


def test_invalid_input():
    claim, policy = _load("CLM-SYN-001")
    del claim["incident"]
    r = _run(claim, policy)
    assert r.status == "invalid_input" and r.decision.route == "human_review"


def test_invented_citation_rejected(monkeypatch):
    real = arbiter.arbitrate

    def lying(store: EvidenceStore) -> Decision:
        d = real(store)
        return d.model_copy(update={"citations": [*d.citations, "ev-invented", "C-99"]})

    monkeypatch.setattr(arbiter, "arbitrate", lying)
    r = _run(*_load("CLM-SYN-001"))
    assert r.status == "citation_invalid" and r.decision.route == "human_review"
    assert "ev-invented" not in r.decision.citations and "C-99" not in r.decision.citations


@pytest.mark.parametrize("text,zone", [("aile avant gauche et portiere avant gauche", "left_side"),
                                       ("portiere avant droite", "right_side"), ("pare-chocs arriere", "rear"),
                                       ("Front impact at low speed.", "front"), ("Lateral impact.", "unknown")])
def test_zone_of(text, zone):
    assert zone_of(text) == zone


def test_confident_image_cited():
    claim, policy = _load("CLM-SYN-001")
    store = EvidenceStore.model_validate(_run(claim, policy).evidence_store)
    dtype = next(e for e in store.evidences if e.evidence_id.endswith("-damage-type"))
    for conf, cited in ((0.95, True), (0.4, False)):
        dtype.confidence = conf
        d = arbiter.arbitrate(store)
        assert d.decision == "covered" and (dtype.evidence_id in d.citations) == cited


def test_estimate_pdf(tmp_path):
    from eval.make_test_split import _pdf
    from vericlaim.agents import estimate_agent
    from vericlaim.models import AgentError
    lines = ["Zone: pare-chocs avant", "Montant total TTC: 4250 EUR", "Date du devis: 2026-10-03"]
    (tmp_path / "ok.pdf").write_bytes(_pdf(lines))
    amount = estimate_agent.run(tmp_path / "ok.pdf")[0]
    assert amount.attributes["amount_eur"] == 4250
    (tmp_path / "scan.pdf").write_bytes(_pdf([]))
    (tmp_path / "broken.pdf").write_bytes(b"%PDF-1.4 truncated")
    for name, code in (("scan.pdf", "extraction_failed"), ("broken.pdf", "low_quality")):
        with pytest.raises(AgentError) as e:
            estimate_agent.run(tmp_path / name)
        assert e.value.code == code
