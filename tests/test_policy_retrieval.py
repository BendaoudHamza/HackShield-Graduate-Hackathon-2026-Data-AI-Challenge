import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from vericlaim.config import Settings
from vericlaim.contract import load_contract_clauses
from vericlaim.orchestrator import process_claim
from vericlaim.policy_retrieval import rank_clauses

SYN = ROOT / "data" / "synthetic-dataset"
CONTRACT = SYN / "contracts" / "auto-policy-synthetic.md"


def section(number, kind, scope, effect):
    return f"\n## Clause C-{number} - Scope amendment\nKind: {kind}\nApplies-To: {scope}\nEffect: {effect}\n"


def test_sections_rank_by_query():
    clauses = load_contract_clauses(CONTRACT)
    hits = rank_clauses("panne breakdown engine", clauses, offline=True)
    assert hits[0].clause_id == "C-02"
    assert hits[0].kind == "EXCLUSION"
    assert [h.score for h in hits] == sorted((h.score for h in hits), reverse=True)


@pytest.mark.parametrize(("overlay", "outcome", "required"), [
    (section(10, "EXCLUSION", "mechanical_failure", "deny"), "covered", "C-01"),
    (section(10, "EXCLUSION", "collision", "deny"), "not_covered", "C-10"),
    (section(10, "EXCLUSION", "collision", "deny") + section(11, "avenant", "collision", "allow"), "covered", "C-11"),
    (section(10, "ENDORSEMENT", "collision", "deny") + section(11, "ENDORSEMENT", "collision", "allow"), "undetermined", "C-11"),
])
def test_applicability_and_precedence(tmp_path, overlay, outcome, required):
    path = tmp_path / "amended.md"
    path.write_text(CONTRACT.read_text() + overlay)
    case, policy = [json.loads((SYN / f).read_text())[0] for f in ("claims.json", "policies.json")]
    decision, store = process_claim(case, policy, SYN, path, Settings("", "", ROOT, offline=True))
    assert decision.decision == outcome
    assert f"ev-contract-{required.lower()}" in decision.evidence_ids
    assert required in store.valid_citation_ids()
    if outcome == "undetermined":
        assert decision.needs_human_review and decision.eligible_amount_eur is None


def test_conditional_when_exclusion_only_fires_on_matching_circumstance(tmp_path):
    conditional = (
        "\n## Clause C-12 - Track day exclusion\n"
        "Kind: EXCLUSION\nApplies-To: collision\nEffect: deny\n"
        "When: racing circuit, track day\n\nExcluded on track.\n"
    )
    path = tmp_path / "conditional.md"
    path.write_text(CONTRACT.read_text(encoding="utf-8") + conditional, encoding="utf-8")
    case, policy = [json.loads((SYN / f).read_text(encoding="utf-8"))[0] for f in ("claims.json", "policies.json")]

    # Ordinary parking collision -> stays covered
    dec_parking, _ = process_claim(case, policy, SYN, path, Settings("", "", ROOT, offline=True))
    assert dec_parking.decision == "covered"

    # Matching circumstance -> denied by C-12
    track_case = json.loads(json.dumps(case))
    track_case["incident"]["description"] = "Collision on a racing circuit during a track day."
    dec_track, _ = process_claim(track_case, policy, SYN, path, Settings("", "", ROOT, offline=True))
    assert dec_track.decision == "not_covered"
    assert "ev-contract-c-12" in dec_track.evidence_ids
