import json
from pathlib import Path

import pytest

from vericlaim.pipeline import load_inputs

ROOT = Path(__file__).resolve().parents[1]
DS = ROOT / "data" / "synthetic-dataset"


@pytest.fixture(scope="session")
def env():
    claims, policies, clauses = load_inputs(DS)
    return {"claims": {c["claim_id"]: c for c in claims}, "policies": policies, "clauses": clauses, "ds": DS}


@pytest.fixture(scope="session")
def expected():
    return {e["claim_id"]: e for e in json.loads((DS / "expected-results.json").read_text(encoding="utf-8"))}
