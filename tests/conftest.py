from __future__ import annotations

import copy
import json
import shutil
from collections.abc import Callable
from pathlib import Path

import pytest

from vericlaim.orchestrator import RunConfig, run_batch

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / "data" / "synthetic-dataset"
SAMPLE = ROOT / "data" / "sample-claim"


def kit_claims() -> list[dict]:
    return json.loads((KIT / "claims.json").read_text(encoding="utf-8"))


def kit_labels() -> dict[str, dict]:
    return {x["claim_id"]: x for x in json.loads((KIT / "expected-results.json").read_text(encoding="utf-8"))}


@pytest.fixture(scope="session")
def kit_results():
    results = run_batch(KIT / "claims.json", KIT / "policies.json", None, RunConfig(use_detector=False))
    return {r.store.claim_id: r for r in results}


@pytest.fixture
def make_case(tmp_path: Path) -> Callable:
    """Build a one-claim split in tmp_path from a kit claim, with copied attachments that tests may modify.

    mutate(claim_dict, files_dir) may edit the claim and the copied files in place.
    """

    def _make(claim_id: str, mutate: Callable[[dict, Path], None] | None = None, policies: list | None = None):
        claim = copy.deepcopy(next(c for c in kit_claims() if c["claim_id"] == claim_id))
        files = tmp_path / "files"
        files.mkdir(exist_ok=True)
        new_paths = []
        for p in claim["attachments"]:
            src = (KIT / p).resolve()
            shutil.copy(src, files / src.name)
            new_paths.append(f"files/{src.name}")
        claim["attachments"] = new_paths
        if mutate:
            mutate(claim, files)
        (tmp_path / "claims.json").write_text(json.dumps([claim]), encoding="utf-8")
        pol = policies if policies is not None else json.loads((KIT / "policies.json").read_text(encoding="utf-8"))
        (tmp_path / "policies.json").write_text(json.dumps(pol), encoding="utf-8")
        res = run_batch(tmp_path / "claims.json", tmp_path / "policies.json", tmp_path / "out",
                        RunConfig(use_detector=False))
        return res[0]

    return _make
