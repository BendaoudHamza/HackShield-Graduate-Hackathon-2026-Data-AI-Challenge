"""Parallel agent orchestration: same results as the sequential run, per-agent timeouts, model locks."""

import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from eval.evaluate import HIDDEN_DIR, HIDDEN_V2_DIR, _dev_items, _hidden_items
from eval.perturb import EVAL_PROCESSING_DATE, build_perturbations
from vericlaim import orchestrator, vision
from vericlaim.agents import DocumentAgent, FormAgent, PolicyAgent
from vericlaim.agents.base import Agent, AgentOutcome, AgentResult
from vericlaim.config import REPO_ROOT
from vericlaim.evidence import store_to_dict
from vericlaim.models import ClaimInput
from vericlaim.orchestrator import run_claim

PHOTO_CLAIMS = REPO_ROOT / "data" / "demo-photo-claims" / "claims.json"


def _both(path: Path, claim_id: str | None) -> tuple[Any, Any]:
    kw: dict[str, Any] = {"out_root": None, "processing_date": EVAL_PROCESSING_DATE, "llm": False}
    seq = run_claim(path, claim_id=claim_id, parallel=False, **kw)
    par = run_claim(path, claim_id=claim_id, parallel=True, **kw)
    return seq, par


def _assert_same(seq: Any, par: Any) -> None:
    assert par.decision == seq.decision  # route, decision, amount, rule, citations, error states
    # byte-identical EvidenceStore (evidences in the fixed agent order, same ids, same errors)
    assert json.dumps(store_to_dict(par.store)) == json.dumps(store_to_dict(seq.store))
    assert [s["name"] for s in par.trace["steps"]] == [s["name"] for s in seq.trace["steps"]]
    ran_agents = any(s["name"].startswith("agent:") for s in seq.trace["steps"])  # not if intake failed
    assert par.trace["agents_parallel"] is ran_agents and seq.trace["agents_parallel"] is False


@pytest.mark.parametrize(
    "items",
    [
        pytest.param(lambda: _dev_items(), id="dev"),
        pytest.param(lambda: _hidden_items(HIDDEN_DIR, None), id="hidden_v1"),
        pytest.param(lambda: _hidden_items(HIDDEN_V2_DIR, None), id="hidden_v2"),
    ],
)
def test_parallel_and_sequential_runs_are_identical(items: Any) -> None:
    claims = items()
    assert claims
    for path, claim_id, _ in claims:
        _assert_same(*_both(path, claim_id))


def test_parallel_and_sequential_are_identical_on_every_perturbation(tmp_path: Path) -> None:
    cases = build_perturbations(tmp_path / "work")  # the same cases as the evaluation (10 hidden bases)
    assert len(cases) > 40
    for case in cases:
        _assert_same(*_both(case.claims_path, case.claim_id))


@pytest.mark.skipif(not vision.DAMAGE_MODEL_PATH.is_file(), reason="needs the YOLO weights")
def test_parallel_is_identical_on_a_photo_claim() -> None:
    _assert_same(*_both(PHOTO_CLAIMS, "PHO-001"))


def test_the_switch_turns_parallel_off(monkeypatch: pytest.MonkeyPatch) -> None:
    path, claim_id, _ = _dev_items()[0]
    monkeypatch.setenv("VERICLAIM_PARALLEL", "0")
    assert run_claim(path, claim_id=claim_id, out_root=None).trace["agents_parallel"] is False
    monkeypatch.delenv("VERICLAIM_PARALLEL")
    trace = run_claim(path, claim_id=claim_id, out_root=None).trace
    assert trace["agents_parallel"] is True
    agents = [s for s in trace["steps"] if s["name"].startswith("agent:")]
    assert len(agents) == 5 and all(0 <= s["start_ms"] <= s["end_ms"] for s in agents)


class SlowAgent(Agent):
    name = "slow"

    def _run(self, claim: ClaimInput) -> AgentOutcome:
        time.sleep(3)
        return AgentOutcome()


class BrokenAgent(Agent):
    name = "broken"

    def run(self, claim: ClaimInput) -> AgentResult:  # not even the base class's safety net
        raise RuntimeError("boom")

    def _run(self, claim: ClaimInput) -> AgentOutcome:  # pragma: no cover
        return AgentOutcome()


def test_a_slow_or_failing_agent_does_not_block_the_others() -> None:
    path, claim_id, _ = _dev_items()[0]
    claim = orchestrator.load_claim(path, claim_id=claim_id, processing_date=EVAL_PROCESSING_DATE).claim
    run = orchestrator._Run()
    agents = [FormAgent(), SlowAgent(), BrokenAgent(), DocumentAgent(), PolicyAgent()]
    started = time.perf_counter()
    results = orchestrator.run_agents(run, claim, agents, parallel=True, timeout_s=0.5)
    assert time.perf_counter() - started < 2.5  # did not wait for the 3 s agent
    assert [r.status.agent for r in results] == ["form", "document", "policy"]  # fixed order kept
    steps = {s.name: s for s in run.steps}
    assert [s.name for s in run.steps] == [f"agent:{a.name}" for a in agents]
    assert steps["agent:slow"].status == "failed" and "timed out after 0.5 s" in steps["agent:slow"].detail
    assert steps["agent:broken"].status == "failed" and "RuntimeError: boom" in steps["agent:broken"].detail
    assert {e.source for e in run.errors if e.state.value == "extraction_failed"} >= {
        "agent:slow",
        "agent:broken",
    }
    assert all(r.evidences for r in results)  # the others still produced their evidences


def test_a_timed_out_agent_routes_the_claim_to_a_person(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(orchestrator, "AGENT_TIMEOUT_S", 0.3)
    path, claim_id, _ = _dev_items()[0]
    agents = [FormAgent(), DocumentAgent(), SlowAgent(), PolicyAgent()]
    res = run_claim(path, claim_id=claim_id, out_root=None, agents=agents, parallel=True)
    assert "extraction_failed" in res.decision.error_states
    assert res.decision.route != "automatic"


def test_the_shared_yolo_model_runs_one_inference_at_a_time(monkeypatch: pytest.MonkeyPatch) -> None:
    """The agents of one claim, and several claims on the web server, share one YOLO model."""
    active, peak = 0, 0
    guard = threading.Lock()

    def predict(*args: Any, **kwargs: Any) -> list[Any]:
        nonlocal active, peak
        with guard:
            active += 1
            peak = max(peak, active)
        time.sleep(0.05)
        with guard:
            active -= 1
        boxes = SimpleNamespace(
            xyxy=SimpleNamespace(tolist=lambda: []),
            conf=SimpleNamespace(tolist=lambda: []),
            cls=SimpleNamespace(tolist=lambda: []),
        )
        return [SimpleNamespace(orig_shape=(10, 10), boxes=boxes)]

    fake = SimpleNamespace(predict=predict, ckpt={"train_args": {"imgsz": 64}}, overrides={})
    monkeypatch.setattr(vision, "load_model", lambda model_path=None: fake)
    threads = [threading.Thread(target=vision.detect, args=(Path("x.jpg"),)) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert peak == 1
