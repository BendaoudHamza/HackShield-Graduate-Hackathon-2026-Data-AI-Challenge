"""Repository paths used by the pipeline."""

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = REPO_ROOT / "data"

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
