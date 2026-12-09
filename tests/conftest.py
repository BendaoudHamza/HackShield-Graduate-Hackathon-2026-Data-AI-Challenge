import json
import os
import shutil
from pathlib import Path

# Tests reproductibles quelle que soit la machine : le modele de vision reel est desactive
# par defaut (les tests de vision l'injectent explicitement).
os.environ.setdefault("VERICLAIM_VISION", "off")

import pytest

from vericlaim.orchestrator import Pipeline

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "data" / "sample-claim"
DATASET = ROOT / "data" / "synthetic-dataset"


@pytest.fixture(scope="session")
def pipeline() -> Pipeline:
    return Pipeline()


@pytest.fixture(scope="session")
def expected() -> dict:
    return {e["claim_id"]: e for e in json.loads((DATASET / "expected-results.json").read_text("utf-8"))}


@pytest.fixture
def make_claim(tmp_path):
    """Cree un dossier isole dans tmp_path a partir de CLM-SYN-001, avec modifications."""

    def _make(overrides: dict | None = None, attachments: list[str] | None = None,
              files: dict[str, bytes | str] | None = None) -> Path:
        base = json.loads((DATASET / "claims.json").read_text("utf-8"))[0]
        base["attachments"] = ["damage-left-side.svg", "repair-estimate.txt"] if attachments is None else attachments
        for name in ("damage-left-side.svg", "damage-front-bumper.svg", "damage-rear-view.svg",
                     "repair-estimate.txt"):
            shutil.copy(SAMPLE / name, tmp_path / name)
        for name, content in (files or {}).items():
            p = tmp_path / name
            p.write_bytes(content) if isinstance(content, bytes) else p.write_text(content, encoding="utf-8")
        for k, v in (overrides or {}).items():
            if isinstance(v, dict) and isinstance(base.get(k), dict):
                base[k].update(v)
            else:
                base[k] = v
        path = tmp_path / "claim.json"
        path.write_text(json.dumps(base), encoding="utf-8")
        return path

    return _make
