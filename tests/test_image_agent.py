import asyncio
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from vericlaim.agents import image_agent
from vericlaim.agents.image_agent import AgentError, Evidence, run

SAMPLE = Path(__file__).resolve().parent.parent / "data" / "sample-claim"
ID_RE = re.compile(r"^ev-[a-z0-9-]+$")


@pytest.fixture(autouse=True)
def mock_env(monkeypatch):
    monkeypatch.setenv("VERICLAIM_MOCK", "1")


@pytest.mark.parametrize("name,area", [
    ("damage-left-side.svg", "left_side"),
    ("damage-front-bumper.svg", "front"),
    ("damage-rear-view.svg", "rear"),
])
def test_sample_svgs(name, area):
    evs = asyncio.run(run({}, {name: SAMPLE / name}))
    assert len(evs) == 3
    for ev in evs:
        assert isinstance(ev, Evidence) and ID_RE.match(ev.evidence_id)
        assert ev.source_type == "image" and ev.attributes["mock"] is True
        assert "latency_ms" in ev.attributes["meta"]
    assert evs[0].attributes["damaged_area"] == area


def test_missing_file():
    with pytest.raises(AgentError) as e:
        asyncio.run(run({}, {"x.png": Path("/nonexistent/x.png")}))
    assert e.value.code == "low_quality"


@pytest.mark.parametrize("name,content", [("empty.png", b""), ("bad.png", b"not a png"), ("bad.svg", b"<svg")])
def test_empty_or_corrupt(tmp_path, name, content):
    p = tmp_path / name
    p.write_bytes(content)
    with pytest.raises(AgentError) as e:
        asyncio.run(run({}, {name: p}))
    assert e.value.code == "low_quality"


def test_no_images():
    assert asyncio.run(run({}, {"estimate": SAMPLE / "repair-estimate.txt"})) == []


def test_invalid_json_twice(monkeypatch):
    monkeypatch.setenv("VERICLAIM_MOCK", "0")
    monkeypatch.setenv("LLM_API_KEY", "fake")
    monkeypatch.setenv("LLM_MODEL", "fake-model")
    calls = []

    async def fake_completion(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="not json"))])

    monkeypatch.setattr(image_agent.litellm, "acompletion", fake_completion)
    with pytest.raises(AgentError) as e:
        asyncio.run(run({}, {"l.svg": SAMPLE / "damage-left-side.svg"}))
    assert e.value.code == "extraction_failed"
    assert len(calls) == 2 and calls[0]["temperature"] == 0
