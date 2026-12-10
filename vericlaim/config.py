"""Repository paths used by the pipeline."""

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = REPO_ROOT / "data"

# Attachments must be inside the claim file's folder, or inside one of these roots. The shipped
# datasets point outside their folder: the demo photo claims into data/vehide, the official
# synthetic dataset into data/sample-claim ("../sample-claim/...").
DEFAULT_ATTACHMENT_ROOTS = (DATA_DIR / "vehide", DATA_DIR / "sample-claim")
ATTACHMENT_ROOTS_ENV = "VERICLAIM_ATTACHMENT_ROOTS"

SAMPLE_CLAIM = DATA_DIR / "sample-claim" / "claim.json"
SAMPLE_EXPECTED_STORE = DATA_DIR / "sample-claim" / "expected-evidence-store.json"

SYNTHETIC_DIR = DATA_DIR / "synthetic-dataset"
SYNTHETIC_CLAIMS = SYNTHETIC_DIR / "claims.json"
SYNTHETIC_POLICIES = SYNTHETIC_DIR / "policies.json"
SYNTHETIC_EXPECTED = SYNTHETIC_DIR / "expected-results.json"
CONTRACT_PATH = SYNTHETIC_DIR / "contracts" / "auto-policy-synthetic.md"

SCHEMA_PATH = REPO_ROOT / "contracts" / "evidence-store.schema.json"
DAMAGE_MODEL_PATH = REPO_ROOT / "models" / "damage_yolo11s.pt"
RESULTS_DIR = REPO_ROOT / "results"


def attachment_roots() -> tuple[Path, ...]:
    """Folders outside a claim's own folder that its attachments may point into (resolved).

    `VERICLAIM_ATTACHMENT_ROOTS` replaces the default list: folders separated by `os.pathsep`
    (";" on Windows, ":" elsewhere), relative to the repository root or absolute. Set it to an
    empty string to allow only the claim's own folder.
    """
    raw = os.environ.get(ATTACHMENT_ROOTS_ENV)
    if raw is None:
        return tuple(r.resolve() for r in DEFAULT_ATTACHMENT_ROOTS)
    # Empty entries are skipped (an empty entry must not allow the whole repository).
    return tuple((REPO_ROOT / p.strip()).resolve() for p in raw.split(os.pathsep) if p.strip())
