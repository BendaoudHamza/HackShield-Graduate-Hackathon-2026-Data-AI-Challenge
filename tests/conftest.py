"""Fixtures partagees des tests VeriClaim."""

import json
import sys
from pathlib import Path

import pytest

# Racine du projet dans le sys.path pour importer le paquet vericlaim
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture(scope="session")
def syn_dir() -> Path:
    """Dossier du jeu de donnees synthetique."""
    return ROOT / "data" / "synthetic-dataset"


@pytest.fixture(scope="session")
def claims(syn_dir) -> dict:
    """Dossiers synthetiques indexes par claim_id."""
    donnees = json.loads((syn_dir / "claims.json").read_text(encoding="utf-8"))
    return {c["claim_id"]: c for c in donnees}


@pytest.fixture(scope="session")
def policies(syn_dir) -> list:
    """Polices synthetiques."""
    return json.loads((syn_dir / "policies.json").read_text(encoding="utf-8"))
