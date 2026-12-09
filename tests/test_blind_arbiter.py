"""ARCHITECTURE.md : 'Le test minimal consiste a executer l'arbitre avec les pieces brutes indisponibles.'"""

import ast
import inspect
import shutil

from vericlaim import arbiter


def test_arbiter_gives_same_decision_without_raw_files(pipeline, make_claim):
    claim_path = make_claim()
    res = pipeline.run_file(claim_path)
    clauses = {i: c for i, c in pipeline.retriever.retrieve_all().items()}

    # suppression de TOUTES les pieces brutes du dossier
    shutil.rmtree(claim_path.parent)
    assert not claim_path.parent.exists()

    again = arbiter.decide(res.evidence_store, clauses, [])
    assert again.decision == res.decision.decision
    assert again.route == res.decision.route
    assert again.citations == res.decision.citations
    assert again.eligible_amount_eur == res.decision.eligible_amount_eur


def test_arbiter_source_has_no_file_access():
    tree = ast.parse(inspect.getsource(arbiter))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
        elif isinstance(node, ast.Call) and getattr(node.func, "id", None) == "open":
            raise AssertionError("l'arbitre appelle open()")
    assert not imported & {"os", "pathlib", "io", "shutil", "PIL", "pypdf", "agents"}


def test_arbiter_signature_only_accepts_store():
    params = list(inspect.signature(arbiter.decide).parameters)
    assert params == ["store", "clauses", "pipeline_issues"]
