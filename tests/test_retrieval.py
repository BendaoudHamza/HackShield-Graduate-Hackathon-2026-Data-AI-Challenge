"""RAG du contrat : decoupage, recherche, et regles lues depuis un fichier."""
import json

import pytest

from vericlaim.arbiter import arbiter
from vericlaim.garde_fou import expected_decision
from vericlaim.loader import load_clauses, load_contract_rules
from vericlaim.orchestrator import build_store_for
from vericlaim.pipeline import decide
from vericlaim.retrieval import ClauseIndex, retrieve_clauses, split_passages
from vericlaim.rules import apply_rules

TOPICS = ["assistance voyage", "bagages", "protection juridique", "incendie", "inondation", "vandalisme",
          "remorquage", "vehicule de remplacement", "cotisation", "resiliation"]


def _long_contract(tmp_path, n=80):
    """Contrat de n+3 clauses ; les clauses utiles portent d'autres numeros que le contrat fourni."""
    parts = [f"## Clause C-{i:03d} - {TOPICS[i % 10]} {i}\n\n" + f"Conditions relatives a {TOPICS[i % 10]}. " * 20
             for i in range(10, 10 + n)]
    parts.insert(40, "## Clause C-201 - Collision damage\n\nCollision damage is covered between the policy "
                     "effective dates. Voir clause C-203.")
    parts.insert(60, "## Clause C-202 - Mechanical failure\n\nMechanical failure without collision is excluded.")
    parts.append("## Clause C-203 - Deductible\n\nThe deductible is subtracted from the repair amount.")
    contract = tmp_path / "long.md"
    contract.write_text("\n\n".join(parts), encoding="utf-8")
    rules = {"coverage": {"collision": {"guarantee": "collision_damage", "clause": "C-201"}},
             "exclusions": {"mechanical_failure": "C-202"}, "evidence_clause": "C-010",
             "fraud_clause": "C-011", "deductible_clause": "C-203"}
    contract.with_suffix(".rules.json").write_text(json.dumps(rules), encoding="utf-8")
    return contract


def test_passages_courts_et_sans_perte():
    text = " ".join(f"Phrase numero {i}." for i in range(200))
    passages = split_passages(text, 300)
    assert all(len(p) <= 300 for p in passages) and " ".join(passages) == text


def test_recherche_trouve_la_bonne_clause_dans_un_long_contrat(tmp_path):
    clauses = load_clauses(_long_contract(tmp_path))
    found = ClauseIndex(clauses).search("mechanical failure of the engine without collision", k=2)
    assert found[0].clause_id == "C-202" and len(found) < 10


def test_renvoi_et_clause_requise_ajoutes(tmp_path):
    clauses = load_clauses(_long_contract(tmp_path))
    ids = [c.clause_id for c in ClauseIndex(clauses).search("collision damage", required=["C-010"], k=1)]
    assert ids[:2] == ["C-010", "C-201"] and "C-203" in ids


@pytest.mark.parametrize("claim_id, attendu", [("CLM-SYN-001", {"C-201", "C-203"}), ("CLM-SYN-004", {"C-202"})])
def test_autre_contrat_cite_ses_propres_clauses(tmp_path, monkeypatch, claim_id, attendu):
    monkeypatch.setenv("VERICLAIM_CONTRACT", str(_long_contract(tmp_path)))
    decision = decide(build_store_for(claim_id))
    assert attendu <= set(decision.citations)


def test_llm_ne_recoit_que_les_clauses_retrouvees(tmp_path, monkeypatch):
    monkeypatch.setenv("VERICLAIM_CONTRACT", str(_long_contract(tmp_path)))
    store, clauses = build_store_for("CLM-SYN-001").store, load_clauses()
    verdict = expected_decision(store, apply_rules(store))
    selected = retrieve_clauses(store, clauses, [c for c in verdict.citations if c.startswith("C-")])
    prompts = []

    def llm(prompt):
        prompts.append(prompt)
        return json.dumps({"explanation": "Voir C-201.", "citations": ["C-201"]})

    arbiter(store, selected, apply_rules(store), verdict, llm)
    assert len(selected) < 10 < len(clauses) and len(prompts[0]) < 8000


def test_regle_vers_clause_inexistante_refusee(tmp_path):
    contract = _long_contract(tmp_path)
    contract.write_text("## Clause C-201 - Collision damage\n\nTexte.", encoding="utf-8")
    with pytest.raises(ValueError):
        load_contract_rules(contract)
