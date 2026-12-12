"""The side reader: the damaged side read from the claim's description, written as one record (no model, no
database for the record itself; the pipeline test uses Postgres).
"""

from __future__ import annotations

import httpx
import pytest

from conftest import needs_postgres
from vericlaim.agents.side_reader import MODEL_CONFIDENCE, OllamaSideModel, SideReadError, side_record
from vericlaim.config import Settings


class FakeSideModel:
    """Answers a fixed side, or raises the configured error."""

    name = "fake-side-model"

    def __init__(self, side=None, error: Exception | None = None):
        self.side = side or {}
        self.error = error
        self.texts: list[str] = []

    def read(self, text):
        self.texts.append(text)
        if self.error:
            raise self.error
        return self.side


def test_the_record_names_the_side_and_who_read_it():
    record = side_record("Hit from behind.", {"front_rear": "rear"}, "qwen3-vl:8b-instruct", MODEL_CONFIDENCE)
    assert record.evidence_id == "ev-form-description-side" and record.source_ref == "incident/description"
    assert record.claim == "The description puts the damage on the rear of the car."
    assert record.attributes == {"text": "Hit from behind.", "front_rear": "rear", "left_right": None,
                                 "reader": "qwen3-vl:8b-instruct"}
    assert record.confidence == 0.9


def test_a_description_without_a_side_says_so():
    record = side_record("Accrochage en ville.", {}, "qwen3-vl:8b-instruct", MODEL_CONFIDENCE)
    assert record.claim == "The description does not say which side of the car is damaged."


def answering(monkeypatch, status: int, content: str) -> None:
    def post(url, json, timeout):
        return httpx.Response(status, json={"message": {"content": content}}, request=httpx.Request("POST", url))
    monkeypatch.setattr(httpx, "post", post)


def test_the_model_answer_keeps_only_the_allowed_values(monkeypatch):
    """'none' and anything outside the schema count as no side."""
    answering(monkeypatch, 200, '{"front_rear": "rear", "left_right": "none"}')
    assert OllamaSideModel(Settings()).read("Hit from behind.") == {"front_rear": "rear"}
    answering(monkeypatch, 200, '{"front_rear": "roof", "left_right": "left"}')
    assert OllamaSideModel(Settings()).read("x") == {"left_right": "left"}


@pytest.mark.parametrize(("status", "content"), [(404, '{"error": "model not found"}'), (200, "not json"),
                                                 (200, "[1, 2]")])
def test_a_model_that_fails_raises_a_clear_error(monkeypatch, status, content):
    answering(monkeypatch, status, content)
    with pytest.raises(SideReadError, match="qwen3-vl:8b-instruct gave no answer|did not answer with a JSON object"):
        OllamaSideModel(Settings(side_model="qwen3-vl:8b-instruct")).read("x")


@needs_postgres
def test_the_pipeline_stores_the_side_and_falls_back_to_the_regex(client):
    """With a working model the record is the model's; with a failing one it is the regex's, the run is an error,
    and the claim is still decided as usual (no error record for rule 4).
    """
    from vericlaim.config import get_settings
    from vericlaim.db import AgentRunRow, ClaimRow, new_session
    from vericlaim.evidence_store import load_evidences
    from vericlaim.orchestrator import Models, run_claim
    from vericlaim.store import load_dataset

    settings = get_settings()
    with new_session() as session:
        load_dataset(session, settings)
        claim = session.get(ClaimRow, "CLM-SYN-001")
        claim.incident_description = "Someone backed into my boot on the right."
        session.commit()
        model = FakeSideModel({"front_rear": "rear", "left_right": "right"})
        first = run_claim(session, "CLM-SYN-001", Models(sides=model), settings)
        side = {e.evidence_id: e for e in load_evidences(session, "CLM-SYN-001")}["ev-form-description-side"]
        assert (side.attributes["front_rear"], side.attributes["reader"]) == ("rear", "fake-side-model")
        assert model.texts == ["Someone backed into my boot on the right."]

        failing = FakeSideModel(error=SideReadError("fake-side-model gave no answer: model not found"))
        record = run_claim(session, "CLM-SYN-001", Models(sides=failing), settings)
        records = {e.evidence_id: e for e in load_evidences(session, "CLM-SYN-001")}
        side = records["ev-form-description-side"]
        assert (side.attributes["front_rear"], side.attributes["left_right"]) == (None, "right")
        assert side.attributes["reader"] == "regex (the model failed)"
        assert not any(e.attributes.get("error_state") for e in records.values())
        run = session.query(AgentRunRow).filter_by(claim_id="CLM-SYN-001", agent="side_reader") \
            .order_by(AgentRunRow.run_id.desc()).first()
        assert run.status == "error" and "model not found" in run.errors[0]
        assert (record.rule, record.route) == (first.rule, first.route)
