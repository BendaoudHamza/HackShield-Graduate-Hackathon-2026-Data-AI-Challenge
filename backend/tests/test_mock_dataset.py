"""Spec 004: the mock dataset in data/mock-dataset (dev and holdout). The generator is reproducible and labels each
claim without the decision code; every claim loads; and with stand-in models (fake image models, and a document
model that answers each document's true fields) the claims get the results their labels state, except the known
failures listed below, each a gap the mock data found.

The database tests are skipped when Postgres is not reachable.
"""

from __future__ import annotations

import ast
import hashlib
import inspect
import json
from collections import Counter
from pathlib import Path

import pytest

from conftest import REPO, FakeDetector, FakeLocator, needs_postgres
from vericlaim import documents, mock_data
from vericlaim.__main__ import differences
from vericlaim.config import get_settings
from vericlaim.consistency import sides
from vericlaim.db import ClaimRow, new_session
from vericlaim.orchestrator import Models, run_claim
from vericlaim.store import load_dataset

MOCK = REPO / "data" / "mock-dataset"
SETS = ("dev", "holdout")
GROUPS = {"perturbation", "edge", "document", "injection", "photo", "contradiction", "wording"}
DECISION_CODE = {"arbiter", "fraud", "consistency", "citations", "orchestrator"}

# Scenarios that fail on purpose, and why. The test fails if one more fails, and also if one of these starts to
# pass, so the list stays true. The five failures this data found on 11 Dec (a photo of the estimate, the visible
# and hidden injections, the damaged side, the place) are fixed.
KNOWN_FAILURES: dict[str, str] = {}


def read(set_name: str, name: str):
    return json.loads((MOCK / set_name / f"{name}.json").read_text(encoding="utf-8"))


def files_of(folder: Path) -> dict[str, bytes]:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


# --------------------------------------------------------------------------- the generator


def test_the_generator_gives_the_committed_folders_byte_for_byte(tmp_path):
    """AC2: the same seeds give the same files, so the committed data/mock-dataset is what the code makes."""
    mock_data.main(tmp_path)
    for set_name in SETS:
        made, committed = files_of(tmp_path / set_name), files_of(MOCK / set_name)
        assert sorted(made) == sorted(committed)
        assert [name for name in made if made[name] != committed[name]] == []


@pytest.mark.parametrize("set_name", SETS)
def test_each_set_is_big_enough_and_has_every_group(set_name):
    """AC3: at least 50 claims, every group, and one expected result and one case line per claim."""
    claims, cases, expected = read(set_name, "claims"), read(set_name, "cases"), read(set_name, "expected-results")
    assert len(claims) >= 50
    assert {c["group"] for c in cases} == GROUPS
    assert [c["claim_id"] for c in claims] == [c["claim_id"] for c in cases] == [e["claim_id"] for e in expected]


def test_no_file_is_shared_except_in_the_reuse_scenarios():
    """AC3, E3: different bytes for every file of both sets, a path listed by two claims only when the scenario
    reuses it, and each real photo used by one claim only.
    """
    seen: dict[str, str] = {}
    for set_name in SETS:
        for name, content in files_of(MOCK / set_name / "files").items():
            digest = hashlib.sha256(content).hexdigest()
            assert digest not in seen, f"{set_name}/{name} has the same bytes as {seen[digest]}"
            seen[digest] = f"{set_name}/{name}"
    photos = []
    for set_name in SETS:
        reuse = {c["claim_id"] for c in read(set_name, "cases")
                 if "attachment_reused" in c["planted_signals"] or c["scenario"].startswith("original of")}
        listed = Counter(path for claim in read(set_name, "claims") for path in claim["attachments"])
        shared = {claim["claim_id"] for claim in read(set_name, "claims")
                  for path in claim["attachments"] if listed[path] > 1}
        assert shared <= reuse
        photos += [p for c in read(set_name, "cases") for p in c["needs"]]
    assert len(photos) == len(set(photos)) == 20


def test_the_generator_imports_nothing_from_the_decision_code():
    """AC4, E2: the labels are written by hand from the plan, never computed by the code they measure."""
    for module in (mock_data, mock_data.docs):
        tree = ast.parse(inspect.getsource(module))
        imported = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
        imported |= {f"{node.module}.{alias.name}" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
                     for alias in node.names}
        assert not [name for name in imported if set(name.split(".")) & DECISION_CODE], module.__name__


def test_every_planted_signal_has_a_weight_or_is_a_contradiction():
    names = set(mock_data.PLAN_WEIGHTS) | mock_data.CONTRADICTIONS
    for set_name in SETS:
        assert {s for c in read(set_name, "cases") for s in c["planted_signals"]} <= names


# --------------------------------------------------------------------------- loading and running (Postgres)


@needs_postgres
@pytest.mark.parametrize("set_name", SETS)
def test_every_claim_loads_and_only_the_rule_1_cases_are_invalid(client, set_name):
    """AC5: step 1 stores every claim, and marks invalid_input exactly the claims labelled with rule 1."""
    rule = {c["claim_id"]: c["expected_rule"] for c in read(set_name, "cases")}
    with new_session() as session:
        rows = load_dataset(session, get_settings(), MOCK / set_name)
        assert len(rows) == len(rule)
        invalid = {r.claim_id for r in session.query(ClaimRow) if r.error_state == "invalid_input"}
    assert invalid == {claim_id for claim_id, n in rule.items() if n == 1}


class TruthSides:
    """Stands in for the side reader: the planted side for a story told in other words, the regex for the others."""

    name = "truth-sides"

    def read(self, text):
        planted = {said: zone for zone, told in mock_data.OTHER_WORDS.items() for said in told}
        return sides(planted.get(text, text))


class TruthModel:
    """Stands in for NuExtract3: answers the true fields of the document being read (set by `knowing_the_file`)."""

    model = "truth-model"

    def __init__(self):
        self.truth: dict | None = None

    def extract(self, text, images):
        t = self.truth or {}
        plates = t.get("plates") or []
        plate = t.get("vehicle_plate") or (plates[0] if plates else None)
        return {"document_type": t.get("document_type"), "document_date": t.get("document_date"),
                "incident_date": t.get("incident_date"), "reference": t.get("reference"), "issuer": t.get("issuer"),
                "location": t.get("location"), "vehicle": {"make_model": t.get("vehicle_make_model"), "plate": plate},
                "third_party": {"plate": next((p for p in plates if p != plate), None), "insurer": None},
                "damage_zone": t.get("damage_zone"), "damaged_parts": t.get("damaged_parts") or [], "line_items": [],
                "total_excl_tax": t.get("total_excl_tax"), "vat": t.get("vat"),
                "total_incl_tax": t.get("total_incl_tax"), "currency": t.get("currency")}

    def unload(self) -> None:
        pass


def wrong(record, expected: dict) -> list[str]:
    """What differs from the label: decision, route, fraud risk, clauses, and the eligible amount of a paid claim."""
    problems = differences(record, expected)
    if "eligible_amount_eur" in expected and record.eligible_amount_eur != expected["eligible_amount_eur"]:
        problems.append(f"eligible: expected {expected['eligible_amount_eur']}, got {record.eligible_amount_eur}")
    return problems


@needs_postgres
def test_the_dev_set_with_stand_in_models(client, monkeypatch):
    """AC6, the jury's "test of at least one perturbation": every dev claim except the real photos, through every
    step with stand-in models. Each fails only if it is a known failure.
    """
    truths = read("dev", "expected-documents")
    reader = TruthModel()
    real = documents.extract_document

    def knowing_the_file(path, *args, **kwargs):
        reader.truth = truths.get(path)
        return real(path, *args, **kwargs)

    monkeypatch.setattr(documents, "extract_document", knowing_the_file)
    settings = get_settings()
    info = {c["claim_id"]: c for c in read("dev", "cases")}
    expected = {e["claim_id"]: e for e in read("dev", "expected-results")}
    failures: dict[str, list[str]] = {}
    with new_session() as session:
        ids = [row.claim_id for row in load_dataset(session, settings, MOCK / "dev")]
        models = Models(FakeDetector(), FakeLocator(), reader, sides=TruthSides())
        for claim_id in ids:
            if info[claim_id]["group"] == "photo":
                continue  # the real photos need the real damage model (python -m vericlaim eval)
            problems = wrong(run_claim(session, claim_id, models, settings), expected[claim_id])
            if problems:
                failures.setdefault(info[claim_id]["scenario"], []).append(f"{claim_id}: {'; '.join(problems)}")
    unexpected = {s: f for s, f in failures.items() if s not in KNOWN_FAILURES}
    assert not unexpected, json.dumps(unexpected, indent=1)
    assert sorted(KNOWN_FAILURES) == sorted(failures)
