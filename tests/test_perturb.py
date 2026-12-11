"""Issue #6: perturbation library, ``python -m vericlaim perturb`` and arbitrary claim files."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from vericlaim.__main__ import main as vericlaim_main
from vericlaim.__main__ import perturb_main
from vericlaim.config import DATA_DIR, REPO_ROOT, Settings
from vericlaim.contract import ContractAnalyzer
from vericlaim.intake import load_claim_file, load_policies
from vericlaim.models.decision import ErrorState
from vericlaim.models.processing import DecisionStatus, ProcessingStatus
from vericlaim.perturb import (
    FABRICATED_ID,
    Perturbation,
    PerturbationError,
    inject_citation,
    perturb_claim,
    shift_incident_date,
)
from vericlaim.pipeline import Orchestrator
from vericlaim.pipeline.__main__ import main as pipeline_main

CLAIMS_FILE = DATA_DIR / "synthetic-dataset" / "claims.json"
SETTINGS = Settings(llm_api_key=None, llm_model=None, runs_dir=Path("unused"), embedding_model=None)
RAW = {raw.data["claim_id"]: raw for raw in load_claim_file(CLAIMS_FILE)}
PROTECTED = [DATA_DIR / "sample-claim" / name for name in ("repair-estimate.txt", "damage-left-side.svg",
                                                            "damage-front-bumper.svg")]
PROTECTED += [DATA_DIR / "team-fixtures" / "repair-estimate-backdated.pdf"]


@pytest.fixture(scope="module")
def factory():
    policies, analyzer = load_policies(), ContractAnalyzer()
    return lambda root: Orchestrator.full(policies=policies, settings=SETTINGS, contract_analyzer=analyzer,
                                          allowed_root=root)


@pytest.fixture(autouse=True)
def bm25_only(monkeypatch):
    monkeypatch.setenv("VERICLAIM_EMBEDDING_MODEL", "none")


def run(factory, claim_id="CLM-SYN-001", **perturbation):
    raw = RAW[claim_id]
    return perturb_claim(raw.data, raw.base_dir, Perturbation(**perturbation), orchestrator=factory)


def assert_evidence_kept(result):
    kept, lost = result.kept_evidence()
    assert kept and not lost, lost


def assert_baseline_001(result):
    decision = result.baseline.decision
    assert (decision.decision, decision.route, decision.eligible_amount_eur) == ("covered", "automatic", 1550.0)
    assert result.baseline.error_states == []


# --- perturbation requests ------------------------------------------------------------------------

@pytest.mark.parametrize("value, shift, expected", [
    ("2026-11-17", "+8d", "2026-11-25"), ("2026-11-17", "-3d", "2026-11-14"),
    ("2026-12-30", "+5d", "2027-01-04"), ("2026-11-17", "2025-06-01", "2025-06-01"),
])
def test_shift_incident_date(value, shift, expected):
    assert shift_incident_date(value, shift) == expected


@pytest.mark.parametrize("request_", [
    {"drop": ("invoice",)}, {"corrupt": ("form",)}, {"swap_estimate": "forged"}, {"swap_image": "roof"},
    {"inject_citation": "random"}, {"shift_date": "next week"}, {"shift_date": "+8w"},
])
def test_invalid_perturbations_are_rejected(request_):
    with pytest.raises(PerturbationError):
        Perturbation(**request_)


def test_empty_perturbation():
    assert Perturbation().empty and not Perturbation(drop=("photo",)).empty


# --- every flag on CLM-SYN-001 --------------------------------------------------------------------

def test_swap_estimate_backdated(factory):
    result = run(factory, swap_estimate="backdated")
    assert_baseline_001(result)
    decision = result.perturbed.decision
    assert (decision.decision, decision.route) == ("undetermined", "fraud_review")
    assert {"C-04", "ev-form-incident-date", "ev-pdf-estimate-date"} <= set(decision.citations)
    assert ErrorState.NEEDS_HUMAN_REVIEW in result.perturbed.error_states
    assert_evidence_kept(result)


def test_shift_date_forward_makes_the_estimate_predate_the_incident(factory):
    result = run(factory, shift_date="+8d")
    assert result.perturbed.evidence_store.get("ev-form-incident-date").attributes["incident_date"] == "2026-11-25"
    assert result.perturbed.decision.route == "fraud_review"
    assert ErrorState.NEEDS_HUMAN_REVIEW in result.perturbed.error_states
    assert_evidence_kept(result)


def test_shift_date_outside_the_policy_period(factory):
    result = run(factory, shift_date="2025-06-01")
    decision = result.perturbed.decision
    assert (decision.decision, decision.route) == ("not_covered", "automatic")
    assert "C-01" in decision.citations and result.perturbed.error_states == []  # a clean automatic refusal


@pytest.mark.parametrize("target, citation", [("estimate", "ev-form-missing-repair-estimate"),
                                              ("photo", "ev-form-missing-damage-photo")])
def test_drop(factory, target, citation):
    result = run(factory, drop=(target,))
    decision = result.perturbed.decision
    assert (decision.decision, decision.route, decision.fraud_risk) == ("undetermined", "human_review", "unknown")
    assert {"C-03", citation} <= set(decision.citations)
    assert ErrorState.NEEDS_HUMAN_REVIEW in result.perturbed.error_states
    assert_evidence_kept(result)


@pytest.mark.parametrize("target", ["estimate", "photo"])
def test_corrupt(factory, target):
    result = run(factory, corrupt=(target,))
    perturbed = result.perturbed
    assert ErrorState.EXTRACTION_FAILED in perturbed.error_states
    assert ErrorState.NEEDS_HUMAN_REVIEW in perturbed.error_states
    assert perturbed.decision.route == "human_review" and perturbed.decision.eligible_amount_eur is None
    failed = [e for e in perturbed.evidence_store.evidences if e.status == "extraction_failed"]
    assert failed and all(e.source_type == ("pdf" if target == "estimate" else "image") for e in failed)
    assert_evidence_kept(result)


def test_swap_image_front_bumper(factory):
    result = run(factory, swap_image="front-bumper")
    decision = result.perturbed.decision
    assert decision.route == "human_review" and decision.eligible_amount_eur is None
    assert ErrorState.NEEDS_HUMAN_REVIEW in result.perturbed.error_states
    images = result.perturbed.evidence_store.by_source("image")
    assert images and all("front" in e.evidence_id for e in images)
    assert_evidence_kept(result)


@pytest.mark.parametrize("kind, injected, code", [("fabricated", FABRICATED_ID, "unknown_evidence"),
                                                  ("irrelevant", "ev-form-reported-by", "not_explained")])
def test_inject_fake_citation(factory, kind, injected, code):
    result = run(factory, inject_citation=kind)
    perturbed = result.perturbed
    assert result.injected_citation == injected
    assert perturbed.decision_status == DecisionStatus.CITATION_INVALID and perturbed.decision is None
    assert perturbed.processing_status == ProcessingStatus.PARTIAL
    assert ErrorState.CITATION_INVALID in perturbed.error_states
    assert [(p.code, p.citation) for p in perturbed.rejected_decision.problems] == [(code, injected)]
    assert perturbed.step("citation_injection").status == "failed"
    assert_evidence_kept(result)


def test_injection_without_a_decision_changes_nothing(factory):
    result = run(factory, corrupt=("estimate",))
    no_decision = result.perturbed.model_copy(update={"decision": None})
    unchanged, injected, note = inject_citation(no_decision, "fabricated")
    assert unchanged is no_decision and injected is None and "no change" in note


def test_combined_perturbations(factory):
    result = run(factory, drop=("photo",), swap_estimate="backdated")
    assert len(result.applied) == 2
    decision = result.perturbed.decision  # missing photo (C-03) outranks the backdated estimate (C-04)
    assert (decision.route, decision.fraud_risk) == ("human_review", "unknown")


def test_nothing_to_drop_is_reported(factory):
    result = run(factory, "CLM-SYN-002", drop=("estimate",))
    assert result.applied == ["drop estimate: no estimate attachment (no change)"]
    assert result.perturbed.decision == result.baseline.decision


def test_original_files_are_never_modified(factory):
    before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in PROTECTED}
    for request_ in ({"corrupt": ("estimate", "photo")}, {"swap_estimate": "backdated", "swap_image": "front-bumper"},
                     {"drop": ("estimate", "photo")}):
        run(factory, **request_)
    assert {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in PROTECTED} == before


def test_attachment_outside_allowed_root_is_not_copied(factory, tmp_path):
    secret = tmp_path / "outside" / "secret.txt"
    secret.parent.mkdir()
    secret.write_text("DEVIS\nMontant total TTC: 1 EUR\n", encoding="utf-8")
    claim = {**RAW["CLM-SYN-001"].data, "attachments": [str(secret)]}
    result = perturb_claim(claim, tmp_path, Perturbation(shift_date="+1d"), orchestrator=factory,
                           allowed_root=tmp_path / "inside")
    store = result.perturbed.evidence_store
    assert store is None or store.get("ev-pdf-estimate-amount") is None  # never read through the workspace


def test_perturbation_does_not_depend_on_claim_id(factory):
    raw = RAW["CLM-SYN-001"]
    renamed = {**raw.data, "claim_id": "CLM-ANY-123"}
    a = perturb_claim(renamed, raw.base_dir, Perturbation(swap_estimate="backdated"), orchestrator=factory)
    b = run(factory, swap_estimate="backdated")
    assert a.perturbed.decision.model_dump(exclude={"claim_id"}) == b.perturbed.decision.model_dump(
        exclude={"claim_id"})


# --- command line ---------------------------------------------------------------------------------

@pytest.mark.parametrize("flags, state", [
    (["--swap-estimate", "backdated"], "needs_human_review"),
    (["--shift-date", "+8d"], "needs_human_review"),
    (["--drop", "estimate"], "needs_human_review"),
    (["--drop", "photo"], "needs_human_review"),
    (["--corrupt", "estimate"], "extraction_failed"),
    (["--corrupt", "photo"], "extraction_failed"),
    (["--swap-image", "front-bumper"], "needs_human_review"),
    (["--inject-fake-citation"], "citation_invalid"),
    (["--inject-fake-citation", "irrelevant"], "citation_invalid"),
])
def test_cli_every_flag_prints_its_error_state(tmp_path, capsys, flags, state):
    summary = tmp_path / "summary.json"
    assert perturb_main(["CLM-SYN-001", *flags, "--no-save", "--json", str(summary)]) == 0
    out = capsys.readouterr().out
    raised = out.split("Error states raised by the perturbation:")[1]
    assert state in raised and "Form/policy evidence kept: 11/11" in out
    data = json.loads(summary.read_text(encoding="utf-8"))
    assert state in data["perturbed_error_states"] and not data["evidence_lost"]
    assert data["baseline"]["decision"] == "covered"


def test_cli_saves_baseline_and_perturbed(tmp_path, capsys):
    assert perturb_main(["CLM-SYN-001", "--inject-fake-citation", "--runs-dir", str(tmp_path)]) == 0
    folder = tmp_path / "perturb" / "CLM-SYN-001"
    assert (folder / "baseline" / "decision.json").exists()
    assert (folder / "perturbed" / "decision.rejected.json").exists()
    assert not (folder / "perturbed" / "decision.json").exists()
    saved = (folder / "perturbed" / "result.json").read_text(encoding="utf-8")
    assert "vericlaim-perturb-" not in saved and json.loads(saved)["decision_status"] == "citation_invalid"


def test_cli_accepts_a_claim_file(tmp_path, capsys):
    claim_file = tmp_path / "claim.json"
    raw = dict(RAW["CLM-SYN-001"].data)
    raw["attachments"] = [str((CLAIMS_FILE.parent / a).resolve()) for a in raw["attachments"]]
    claim_file.write_text(json.dumps(raw), encoding="utf-8")
    assert perturb_main([str(claim_file), "--shift-date", "+8d", "--no-save"]) == 0
    assert "fraud_review" in capsys.readouterr().out


@pytest.mark.parametrize("argv, message", [
    (["CLM-NOPE-999", "--drop", "photo"], "not found"),
    (["CLM-SYN-001"], "no perturbation requested"),
    (["CLM-SYN-001", "--shift-date", "tomorrow"], "--shift-date"),
    ([str(CLAIMS_FILE), "--drop", "photo"], "holds 4 claims"),
])
def test_cli_setup_errors(capsys, argv, message):
    assert perturb_main([*argv, "--no-save"]) == 2
    assert message in capsys.readouterr().err


def test_top_level_dispatch(tmp_path, capsys):
    assert vericlaim_main([]) == 0 and "perturb" in capsys.readouterr().out
    assert vericlaim_main(["unknown"]) == 2
    assert vericlaim_main(["run", str(CLAIMS_FILE), "--no-save"]) == 0
    assert "4 decided with valid citations" in capsys.readouterr().out


def test_module_entry_point_offline(tmp_path):
    env = {k: v for k, v in os.environ.items() if k not in ("LLM_API_KEY", "LLM_MODEL")}
    env["VERICLAIM_EMBEDDING_MODEL"] = "none"
    proc = subprocess.run([sys.executable, "-m", "vericlaim", "perturb", "CLM-SYN-001", "--swap-estimate", "backdated",
                           "--no-save"], cwd=REPO_ROOT, env=env, capture_output=True, text=True, timeout=180)
    assert proc.returncode == 0, proc.stderr
    assert "fraud_review" in proc.stdout and "needs_human_review" in proc.stdout


# --- arbitrary, unseen claim files ----------------------------------------------------------------

def test_pipeline_runs_an_unseen_claim_file(tmp_path, capsys):
    """Any claims.json + policies.json + attachment root: no claim-id or policy-id is special."""
    (tmp_path / "files").mkdir()
    (tmp_path / "files" / "devis.txt").write_bytes((DATA_DIR / "sample-claim" / "repair-estimate.txt").read_bytes())
    (tmp_path / "files" / "photo.svg").write_bytes((DATA_DIR / "sample-claim" / "damage-left-side.svg").read_bytes())
    policies = [{"policy_id": "POL-NEW-77", "product": "auto-premium", "effective_from": "2026-01-01",
                 "effective_to": "2026-12-31", "coverage": ["collision_damage"], "deductible_eur": 250}]
    claims = [{"claim_id": "ZZ-UNSEEN-1", "policy_id": "POL-NEW-77",
               "incident": {"date": "2026-11-17", "type": "collision", "description": "Lateral impact while parking."},
               "estimated_amount_eur": 1850, "attachments": ["files/photo.svg", "files/devis.txt"]}]
    (tmp_path / "policies.json").write_text(json.dumps(policies), encoding="utf-8")
    (tmp_path / "claims.json").write_text(json.dumps(claims), encoding="utf-8")
    runs = tmp_path / "runs"
    assert pipeline_main([str(tmp_path / "claims.json"), "--policies", str(tmp_path / "policies.json"),
                          "--allowed-root", str(tmp_path), "--runs-dir", str(runs)]) == 0
    decision = json.loads((runs / "ZZ-UNSEEN-1" / "decision.json").read_text(encoding="utf-8"))
    assert (decision["decision"], decision["route"], decision["eligible_amount_eur"]) == ("covered", "automatic", 1600)
