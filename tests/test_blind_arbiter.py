"""The arbiter decides from the EvidenceStore alone: raw files removed -> same decision."""

import ast
import inspect
import json
import shutil
from pathlib import Path

import pytest

import vericlaim.arbiter as arbiter_module
from vericlaim.arbiter import decide
from vericlaim.contract import load_contract
from vericlaim.evidence import validate_store_dict
from vericlaim.models import EvidenceStore
from vericlaim.orchestrator import run_claim

from conftest import SYN_IDS

FORBIDDEN_FIRST_PARTY = ("vericlaim.intake", "vericlaim.agents", "vericlaim.evidence", "vericlaim.contract")
FORBIDDEN_FIRST_PARTY += ("vericlaim.config", "vericlaim.orchestrator", "vericlaim.cli", "vericlaim.letter")
FORBIDDEN_STDLIB = {
    "os",
    "io",
    "pathlib",
    "shutil",
    "json",
    "glob",
    "tempfile",
    "subprocess",
    "urllib",
    "socket",
}
# Everything that reasons over the EvidenceStore: the arbiter, the shared facts, the consistency
# auditor, the fraud aggregator and the citation-support metric. None may reach raw files.
PURE_MODULES = [
    Path(arbiter_module.__file__).with_name(name)
    for name in ("arbiter.py", "facts.py", "consistency.py", "fraud.py", "traceability.py")
]


@pytest.mark.parametrize("claim_id", SYN_IDS)
def test_same_decision_with_raw_files_removed(synthetic_copy: Path, tmp_path: Path, claim_id: str) -> None:
    clauses = load_contract().as_dict()
    out = tmp_path / "out"
    first = run_claim(synthetic_copy / "claims.json", claim_id=claim_id, out_root=out)
    store_file = out / claim_id / "evidence-store.json"

    # Remove every raw input: the claims file, the policies file and all attachments.
    shutil.rmtree(synthetic_copy.parent / "sample-claim")
    (synthetic_copy / "claims.json").unlink()
    (synthetic_copy / "policies.json").unlink()
    assert not (synthetic_copy / "claims.json").exists()

    data = json.loads(store_file.read_text(encoding="utf-8"))
    validate_store_dict(data)
    reloaded = EvidenceStore.model_validate(data)
    again = decide(reloaded, clauses)
    assert again.model_dump() == first.decision.model_dump()
    assert decide(first.store, clauses).model_dump() == first.decision.model_dump()


def _imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.append(node.module)
    return names


@pytest.mark.parametrize("path", PURE_MODULES, ids=lambda p: p.name)
def test_arbiter_imports_no_io_or_raw_input_modules(path: Path) -> None:
    for name in _imports(path):
        assert not name.startswith(FORBIDDEN_FIRST_PARTY), f"{path.name} imports {name}"
        assert name.split(".")[0] not in FORBIDDEN_STDLIB, f"{path.name} imports {name}"


@pytest.mark.parametrize("path", PURE_MODULES, ids=lambda p: p.name)
def test_arbiter_never_opens_files(path: Path) -> None:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    calls = {
        node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
    }
    assert not calls & {"open", "read_text", "read_bytes", "load_claim", "exec", "eval", "__import__"}


def test_decide_signature_takes_only_store_and_clauses() -> None:
    params = list(inspect.signature(decide).parameters)
    assert params == ["store", "clauses"]
