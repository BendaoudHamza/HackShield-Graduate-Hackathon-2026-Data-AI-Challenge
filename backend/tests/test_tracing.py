"""Langfuse traces of the pipeline steps: one observation per agent run and per decision, all under the claim's trace.
Spans are kept in memory (nothing is sent); the pipeline tests need Postgres.
"""

from __future__ import annotations

import json

import pytest

from conftest import fake_models, needs_postgres
from vericlaim import orchestrator, tracing
from vericlaim.config import Settings, get_settings
from vericlaim.db import new_session


class Side:
    """A side reader that always reads the front left."""

    name = "fake-qwen"

    def read(self, text: str) -> dict[str, str]:
        return {"front_rear": "front", "left_right": "left"}


def output(span) -> object:
    return json.loads(span.attributes["langfuse.observation.output"])


def finished(langfuse_memory) -> list:
    """The spans sent so far (the client sends them in batches: flush first)."""
    client, exporter = langfuse_memory
    client.flush()
    return list(exporter.get_finished_spans())


def test_without_keys_a_step_traces_nothing_and_its_own_errors_pass_through():
    asked = []
    with tracing.step("CLM-SYN-001", "image_agent", settings=Settings()) as trace:
        trace.finish(lambda: asked.append("describe") or {})
    assert trace.observation is None and asked == []
    with pytest.raises(ValueError, match="the step's own error"), \
            tracing.step("CLM-SYN-001", "image_agent", settings=Settings()):
        raise ValueError("the step's own error")


def test_a_step_is_one_observation_of_the_claim_trace(langfuse_memory):
    client, _ = langfuse_memory
    with tracing.step("CLM-SYN-001", "side_reader", "generation", langfuse=client) as trace:
        trace.finish(lambda: {"input": "I was hit from behind.", "output": {"front_rear": "rear"},
                              "model": "qwen3-vl:8b-instruct", "metadata": {"seconds": 1.5}})
    (span,) = finished(langfuse_memory)
    assert span.name == "side_reader" and span.context.trace_id == int(tracing.trace_id("CLM-SYN-001"), 16)
    assert span.attributes["session.id"] == "CLM-SYN-001"
    assert span.attributes["langfuse.observation.type"] == "generation"
    assert span.attributes["langfuse.observation.model.name"] == "qwen3-vl:8b-instruct"
    assert span.attributes["langfuse.observation.input"] == "I was hit from behind."
    assert output(span) == {"front_rear": "rear"}
    assert span.attributes["langfuse.observation.level"] == "DEFAULT"


def test_a_step_with_errors_is_an_error_observation(langfuse_memory):
    client, _ = langfuse_memory
    with tracing.step("CLM-SYN-001", "document_agent", langfuse=client) as trace:
        trace.finish(lambda: {"output": [], "errors": ["model server not reachable", "page 2 unreadable"]})
    (span,) = finished(langfuse_memory)
    assert span.attributes["langfuse.observation.level"] == "ERROR"
    assert span.attributes["langfuse.observation.status_message"] == "model server not reachable; page 2 unreadable"


def test_a_step_that_raises_is_an_error_observation_and_the_error_passes_through(langfuse_memory):
    client, _ = langfuse_memory
    with pytest.raises(KeyError), tracing.step("CLM-SYN-001", "decision", langfuse=client):
        raise KeyError("CLM-SYN-001")
    (span,) = finished(langfuse_memory)
    assert span.attributes["langfuse.observation.level"] == "ERROR"
    assert span.attributes["langfuse.observation.status_message"] == "KeyError: 'CLM-SYN-001'"


def test_a_broken_langfuse_never_stops_the_step():
    class Down:
        def start_as_current_observation(self, **kwargs):
            raise ConnectionError("langfuse is down")

    ran = []
    with tracing.step("CLM-SYN-001", "image_agent", langfuse=Down(), flush=True) as trace:
        ran.append("step")
        trace.finish(lambda: {})
    assert ran == ["step"] and trace.observation is None


def test_a_failing_description_of_the_step_is_dropped(langfuse_memory):
    client, _ = langfuse_memory
    with tracing.step("CLM-SYN-001", "decision", langfuse=client) as trace:
        trace.finish(lambda: 1 / 0)
    (span,) = finished(langfuse_memory)  # the observation still ends, without output
    assert "langfuse.observation.output" not in span.attributes


# --------------------------------------------------------------------------- the pipeline (Postgres)


@needs_postgres
def test_every_step_of_a_claim_lands_in_its_trace(loaded, langfuse_memory, monkeypatch):
    client, _ = langfuse_memory
    monkeypatch.setattr(tracing, "client", lambda settings: client)
    with new_session() as session:
        record = orchestrator.run_claim(session, "CLM-SYN-001", fake_models(sides=Side()), get_settings())
    spans = {s.name: s for s in finished(langfuse_memory)}
    assert {"image_agent", "document_agent", "side_reader", "decision", "policy_rag"} <= set(spans)
    assert {s.context.trace_id for s in spans.values()} == {int(tracing.trace_id("CLM-SYN-001"), 16)}

    image = spans["image_agent"]
    assert image.attributes["langfuse.observation.type"] == "agent"
    assert json.loads(image.attributes["langfuse.observation.metadata.model"]) == "fake-detector + fake-locator"
    assert any(e["evidence_id"].startswith("ev-image-") for e in output(image))
    side = spans["side_reader"]
    assert side.attributes["langfuse.observation.type"] == "generation"
    assert side.attributes["langfuse.observation.model.name"] == "fake-qwen"
    assert side.attributes["langfuse.observation.input"] == "Lateral impact while parking."  # what it read
    assert output(side)[0]["attributes"]["left_right"] == "left"
    decision = spans["decision"]
    assert output(decision)["decision"] == record.decision
    assert json.loads(decision.attributes["langfuse.observation.metadata.rule"]) == record.rule


@needs_postgres
def test_a_crashing_agent_is_an_error_step(loaded, langfuse_memory, monkeypatch):
    client, _ = langfuse_memory
    monkeypatch.setattr(tracing, "client", lambda settings: client)

    def crash(*args, **kwargs):
        raise RuntimeError("the image agent crashed")

    monkeypatch.setattr(orchestrator, "run_image_agent", crash)
    with new_session() as session:
        orchestrator.run_claim(session, "CLM-SYN-001", fake_models(), get_settings())
    image = next(s for s in finished(langfuse_memory) if s.name == "image_agent")
    assert image.attributes["langfuse.observation.level"] == "ERROR"
    assert "the image agent crashed" in image.attributes["langfuse.observation.status_message"]
    assert [e["evidence_id"] for e in output(image)] == ["ev-image-agent-failed"]
