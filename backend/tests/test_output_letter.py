import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.main import app
from app.services.arbitration import arbitrate
from app.services.output_letter import draft_letter
from test_arbitration import _store


@pytest.mark.parametrize(
    ("case", "letter_type", "expected_text"),
    [
        (1, "coverage_proposal", "1\u202f550,00 €"),
        (2, "review_notice", "La prise en charge reste à déterminer."),
        (3, "review_notice", "La prise en charge reste à déterminer."),
        (4, "decline_proposal", "C-02"),
    ],
)
def test_letter_uses_only_the_arbitration_result(case, letter_type, expected_text, monkeypatch):
    settings = Settings(groq_api_key="")
    decision = arbitrate(_store(case), settings)

    def fail_open(*args, **kwargs):
        pytest.fail("The letter writer must not read claim files")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", fail_open)
        result = draft_letter(decision, settings)
    assert result.status == "draft"
    assert result.letter_type == letter_type
    assert expected_text in result.body
    assert "ev-" not in result.body
    assert "fraude" not in result.body.casefold()


@pytest.mark.parametrize(
    ("reply", "status"),
    [("valid", "generated"), ("false_promise", "rejected"), ("outage", "unavailable")],
)
def test_letter_route_validates_generated_phrasing(monkeypatch, reply, status):
    decision = arbitrate(_store(1), Settings(groq_api_key=""))
    monkeypatch.setitem(app.dependency_overrides, get_settings, lambda: Settings(groq_api_key="test"))

    def mock_post(url, **kwargs):
        payload = kwargs["json"]
        assert payload["response_format"]["json_schema"]["name"] == "output_letter"
        context = json.loads(payload["messages"][1]["content"])
        assert context == {"type_de_lettre": "coverage_proposal"}
        request = httpx.Request("POST", url)
        if reply == "outage":
            return httpx.Response(503, request=request)
        content = json.dumps({
            "opening": "Nous prenons contact avec vous au sujet de votre dossier."
            if reply == "valid" else "Nous vous verserons 9000 € demain.",
            "closing": "Nous vous remercions de votre attention.",
        })
        return httpx.Response(200, request=request, json={"choices": [{"message": {"content": content}}]})

    monkeypatch.setattr(httpx, "post", mock_post)
    response = TestClient(app).post("/claims/output-letter", json=decision.model_dump(mode="json"))
    assert response.status_code == 200
    result = response.json()
    assert result["llm_status"] == status
    assert "1\u202f550,00 €" in result["body"]
    assert "9000" not in result["body"]
    if reply == "valid":
        assert "Nous prenons contact" in result["body"]


def test_letter_route_rejects_contradictory_decision():
    decision = arbitrate(_store(1), Settings(groq_api_key=""))
    decision.route = "human_review"
    response = TestClient(app).post("/claims/output-letter", json=decision.model_dump(mode="json"))
    assert response.status_code == 422
