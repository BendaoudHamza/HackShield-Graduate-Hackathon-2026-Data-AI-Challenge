"""Optional LLM explanation writer, with a FAKE backend (no Ollama needed)."""

import ast
import json
from pathlib import Path

import pytest

import vericlaim.writer as writer_module
from vericlaim.config import REPO_ROOT, SYNTHETIC_CLAIMS
from vericlaim.contract import load_contract
from vericlaim.orchestrator import PipelineResult, run_claim
from vericlaim.writer import LLM_ENV, OllamaBackend, build_input, validate_output, write_natural

from conftest import SYN_IDS

CLAUSES = load_contract().as_dict()

VALID_EXPLANATION = (
    "The claim is covered [C-01]. The incident on 2026-11-17 [ev-form-incident-date] is within the "
    "policy period [ev-policy-period]. The repair estimate states 1850 EUR [ev-pdf-estimate-amount]. "
    "After the 300 EUR deductible [ev-policy-deductible] the eligible amount is 1550 EUR [C-05]."
)
VALID_LETTER = (
    "DRAFT - for review by a claims handler. Dear policyholder, your claim is covered under [C-01]. "
    "The eligible amount is 1550 EUR after the deductible [C-05]. Kind regards."
)


def answer(explanation: str = VALID_EXPLANATION, letter: str = VALID_LETTER) -> str:
    return json.dumps({"explanation": explanation, "letter": letter})


class FakeBackend:
    """Returns the queued answers in order (the last one repeats); records every conversation."""

    model = "fake-llm"
    gpu_layers = 0

    def __init__(self, *answers: str) -> None:
        self.answers = list(answers)
        self.calls: list[list[dict[str, str]]] = []

    def __call__(self, messages: list[dict[str, str]]) -> str:
        self.calls.append([dict(m) for m in messages])
        return self.answers[min(len(self.calls), len(self.answers)) - 1]


@pytest.fixture(scope="module")
def syn001() -> PipelineResult:
    res = run_claim(SYNTHETIC_CLAIMS, claim_id="CLM-SYN-001", out_root=None, llm=False)
    assert res.decision.rule_fired == "R7_covered"
    return res


def _write(res: PipelineResult, backend: FakeBackend) -> writer_module.WriterResult:
    return write_natural(res.decision, res.store, CLAUSES, backend=backend, enabled=True)


def test_valid_output_is_accepted_first_try(syn001: PipelineResult) -> None:
    w = _write(syn001, FakeBackend(answer()))
    assert (w.outcome, w.attempts, w.regenerations, w.reasons) == ("accepted", 1, 0, [[]])
    assert w.explanation == VALID_EXPLANATION and w.letter == VALID_LETTER
    assert w.to_trace()["model"] == "fake-llm" and w.latency_ms >= 0


def test_invented_evidence_id_is_regenerated_then_falls_back(syn001: PipelineResult) -> None:
    bad = answer(VALID_EXPLANATION + " See also [ev-invented-photo].")
    backend = FakeBackend(bad)
    w = _write(syn001, backend)
    assert (w.outcome, w.attempts, w.regenerations) == ("fallback", 3, 2)
    assert w.explanation is None and w.letter is None
    assert all(any("ev-invented-photo" in r for r in attempt) for attempt in w.reasons)
    # each regeneration is asked with the validator's reasons
    assert "ev-invented-photo" in backend.calls[1][-1]["content"]
    assert "rejected by the validator" in backend.calls[1][-1]["content"]


def test_rejected_then_corrected_output_is_accepted(syn001: PipelineResult) -> None:
    w = _write(syn001, FakeBackend(answer(letter="Dear policyholder, covered [C-01] [C-05]."), answer()))
    assert (w.outcome, w.attempts, w.regenerations) == ("accepted", 2, 1)
    assert any("DRAFT" in r for r in w.reasons[0])


@pytest.mark.parametrize(
    ("explanation", "expected_reason"),
    [
        (VALID_EXPLANATION + " The car is worth 12000 EUR.", "numbers that are not in the input: 12000"),
        (VALID_EXPLANATION.replace("1550 EUR", "1550.50 EUR"), "numbers that are not in the input: 1550.5"),
        (
            VALID_EXPLANATION + " It was reported on 2026-11-30.",
            "dates that are not in the input: 2026-11-30",
        ),
        (VALID_EXPLANATION + " This claim is fraudulent.", "forbidden wording: fraudulent"),
        (VALID_EXPLANATION + " La fraude avérée est exclue.", "forbidden wording: fraude averee"),
        (VALID_EXPLANATION + " Nothing is proven.", "forbidden wording: proven"),
        (VALID_EXPLANATION.replace("[C-05]", ""), "does not cite the required clause(s) C-05"),
        (VALID_EXPLANATION + " [C-04]", "IDs that are not in the decision's citations: C-04"),
    ],
)
def test_each_rule_rejects(syn001: PipelineResult, explanation: str, expected_reason: str) -> None:
    payload = build_input(syn001.decision, syn001.store, CLAUSES)
    _, reasons = validate_output(answer(explanation), payload, syn001.decision)
    assert any(expected_reason in r for r in reasons), reasons


def test_dates_and_numbers_written_differently_but_present_are_accepted(syn001: PipelineResult) -> None:
    payload = build_input(syn001.decision, syn001.store, CLAUSES)
    text = (
        "Le sinistre du 17 novembre 2026 [ev-form-incident-date] est couvert [C-01]. Le devis de 1 850 EUR "
        "[ev-pdf-estimate-amount], moins 300,00 EUR, donne 1 550 EUR [C-05] (CLM-SYN-001, R7_covered)."
    )
    letter = "BROUILLON - a relire. Votre sinistre est couvert [C-01] [C-05]."
    assert validate_output(answer(text, letter), payload, syn001.decision)[1] == []


@pytest.mark.parametrize("raw", ["not json", "[1, 2]", json.dumps({"explanation": "x"})])
def test_malformed_answers_are_rejected(syn001: PipelineResult, raw: str) -> None:
    payload = build_input(syn001.decision, syn001.store, CLAUSES)
    texts, reasons = validate_output(raw, payload, syn001.decision)
    assert texts is None and reasons


def test_ollama_unreachable_uses_the_template_and_records_why(syn001: PipelineResult) -> None:
    backend = OllamaBackend(model="qwen2.5:3b", gpu_layers=0, url="http://127.0.0.1:9")  # nothing listens
    w = write_natural(syn001.decision, syn001.store, CLAUSES, backend=backend, enabled=True)
    assert w.outcome == "fallback" and w.explanation is None
    assert "ollama unreachable" in (w.reason or "")
    assert w.to_trace()["enabled"] is True and w.to_trace()["num_gpu"] == 0


def test_disabled_by_default(monkeypatch: pytest.MonkeyPatch, syn001: PipelineResult) -> None:
    monkeypatch.delenv(LLM_ENV, raising=False)
    w = write_natural(syn001.decision, syn001.store, CLAUSES, backend=FakeBackend(answer()))
    assert (w.enabled, w.outcome, w.attempts) == (False, "disabled", 0)
    res = run_claim(SYNTHETIC_CLAIMS, claim_id="CLM-SYN-001", out_root=None)
    assert res.trace["writer"]["outcome"] == "disabled"
    assert "writer" not in {s["name"] for s in res.trace["steps"]}


def test_num_gpu_defaults_to_cpu(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(writer_module.NUM_GPU_ENV, raising=False)
    assert OllamaBackend().gpu_layers == 0
    monkeypatch.setenv(writer_module.NUM_GPU_ENV, "99")
    assert OllamaBackend().gpu_layers == 99
    monkeypatch.setenv(writer_module.NUM_GPU_ENV, "not-a-number")
    assert OllamaBackend().gpu_layers == 0


def test_the_llm_sees_only_the_decision_cited_evidences_and_clauses(syn001: PipelineResult) -> None:
    backend = FakeBackend(answer())
    _write(syn001, backend)
    sent = "\n".join(m["content"] for m in backend.calls[0])
    payload = build_input(syn001.decision, syn001.store, CLAUSES)
    assert set(payload) == {"decision", "evidences", "clauses"}
    assert {e["evidence_id"] for e in payload["evidences"]} <= set(syn001.decision.citations)
    assert set(payload["clauses"]) == {c for c in syn001.decision.citations if c.startswith("C-")}
    for leaked in (
        str(REPO_ROOT),
        "sample-claim/",
        "source_ref",
        "reported_by",
        "attachments",
        'policyholder"',
    ):
        assert leaked not in sent


def test_writer_module_cannot_reach_claim_files() -> None:
    tree = ast.parse(Path(writer_module.__file__).read_text(encoding="utf-8"))
    imported = {
        alias.name if isinstance(node, ast.Import) else f"{node.module}.{alias.name}"
        for node in ast.walk(tree)
        if isinstance(node, ast.Import | ast.ImportFrom)
        for alias in node.names
    }
    forbidden = ("vericlaim.intake", "vericlaim.orchestrator", "pathlib", "ClaimInput", "shutil", "glob")
    assert not [i for i in imported if any(f in i for f in forbidden)], imported
    calls = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    assert "open" not in calls


def _canonical(out: Path, cid: str) -> tuple[dict, str, str]:
    d = json.loads((out / cid / "decision.json").read_text(encoding="utf-8"))
    d.pop("explanation_natural", None)
    d.pop("letter_natural", None)
    return (
        d,
        (out / cid / "evidence-store.json").read_text(encoding="utf-8"),
        (out / cid / "letter.md").read_text(encoding="utf-8"),
    )


@pytest.mark.parametrize("cid", SYN_IDS)
def test_decision_is_identical_with_the_writer_on_or_off(tmp_path: Path, cid: str) -> None:
    class AnyDecisionBackend(FakeBackend):
        """A valid answer for whatever decision it is given (cites the required clauses)."""

        def __call__(self, messages: list[dict[str, str]]) -> str:
            self.calls.append(messages)
            cites = " ".join(
                f"[{c}]"
                for c in json.loads(messages[1]["content"].split("\n\nBoth")[0])["decision"]["citations"]
                if c.startswith("C-")
            )
            return answer(f"The decision is explained here {cites}.", f"DRAFT. Dear policyholder {cites}.")

    off = run_claim(SYNTHETIC_CLAIMS, claim_id=cid, out_root=tmp_path / "off", llm=False)
    on = run_claim(
        SYNTHETIC_CLAIMS, claim_id=cid, out_root=tmp_path / "on", llm=True, llm_backend=AnyDecisionBackend()
    )
    assert on.writer is not None and on.writer.outcome == "accepted"
    assert on.decision.model_dump() == off.decision.model_dump()  # decision, route, amounts, citations, score
    assert _canonical(tmp_path / "on", cid) == _canonical(tmp_path / "off", cid)
    on_json = json.loads((tmp_path / "on" / cid / "decision.json").read_text(encoding="utf-8"))
    assert on_json["explanation_natural"].startswith("The decision is explained here")
    assert on_json["explanation"] == off.decision.explanation  # the canonical text stays the template
    assert (tmp_path / "on" / cid / "letter_natural.md").is_file()
    assert not (tmp_path / "off" / cid / "letter_natural.md").exists()
    assert on.trace["writer"]["outcome"] == "accepted" and off.trace["writer"]["outcome"] == "disabled"


def test_a_stale_natural_letter_is_removed_when_the_writer_is_off(tmp_path: Path) -> None:
    run_claim(
        SYNTHETIC_CLAIMS,
        claim_id="CLM-SYN-001",
        out_root=tmp_path,
        llm=True,
        llm_backend=FakeBackend(answer()),
    )
    assert (tmp_path / "CLM-SYN-001" / "letter_natural.md").is_file()
    run_claim(SYNTHETIC_CLAIMS, claim_id="CLM-SYN-001", out_root=tmp_path, llm=False)
    assert not (tmp_path / "CLM-SYN-001" / "letter_natural.md").exists()
