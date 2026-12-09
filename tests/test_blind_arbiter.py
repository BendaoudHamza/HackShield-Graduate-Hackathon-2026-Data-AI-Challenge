"""The arbiter never sees raw files (ARCHITECTURE.md, EVALUATOR_GUIDE.md traceability check 4)."""

import ast
import json
from pathlib import Path

from tests.conftest import ROOT
from vericlaim.arbiter import arbiter as arbiter_module
from vericlaim.arbiter.arbiter import arbitrate
from vericlaim.cli import main as cli_main
from vericlaim.models import EvidenceStore

ALLOWED_IMPORTS = {"__future__", "vericlaim.models", "vericlaim.policy_logic", "vericlaim.textnorm"}
FORBIDDEN_NAMES = {"open", "Path", "pathlib", "os", "io", "subprocess", "requests", "urllib", "exec", "eval"}
PURE_MODULES = [ROOT / "vericlaim" / "arbiter" / "arbiter.py", ROOT / "vericlaim" / "policy_logic.py",
                ROOT / "vericlaim" / "textnorm.py"]


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    mods = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            mods.add(node.module or "")
    return mods


def test_arbiter_imports_only_pure_modules():
    assert _imports(Path(arbiter_module.__file__)) <= ALLOWED_IMPORTS


def test_arbiter_and_helpers_do_no_io():
    for path in PURE_MODULES:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
        mods = {m.split(".")[0] for m in _imports(path)}
        assert not (names & FORBIDDEN_NAMES), f"{path.name} uses {names & FORBIDDEN_NAMES}"
        assert not (mods & FORBIDDEN_NAMES), f"{path.name} imports {mods & FORBIDDEN_NAMES}"


def test_same_decision_with_raw_files_deleted(make_case, tmp_path):
    res = make_case("CLM-SYN-001")
    store_json = (tmp_path / "out" / "CLM-SYN-001" / "evidence_store.json").read_text(encoding="utf-8")
    for f in (tmp_path / "files").iterdir():  # raw attachments become unavailable
        f.unlink()
    again = arbitrate(EvidenceStore.model_validate_json(store_json))
    assert again.model_dump(exclude={"run_id"}) == res.decision.model_dump(exclude={"run_id"})


def test_cli_arbitrate_from_json_only(make_case, tmp_path, capsys):
    make_case("CLM-SYN-003")
    store_path = tmp_path / "out" / "CLM-SYN-003" / "evidence_store.json"
    for f in (tmp_path / "files").iterdir():
        f.unlink()
    assert cli_main(["arbitrate", str(store_path)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["route"] == "fraud_review"
