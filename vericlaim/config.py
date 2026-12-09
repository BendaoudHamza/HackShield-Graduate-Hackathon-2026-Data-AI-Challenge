"""Chemins et parametres du projet. Aucun secret ici (voir .env.example)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
SYNTHETIC_DIR = DATA_DIR / "synthetic-dataset"
SAMPLE_CLAIM_DIR = DATA_DIR / "sample-claim"
CONTRACT_PATH = SYNTHETIC_DIR / "contracts" / "auto-policy-synthetic.md"
SCHEMA_PATH = ROOT / "contracts" / "evidence-store.schema.json"
RESULTS_DIR = ROOT / "results"

# Seuils de routage (a justifier dans le rapport)
FRAUD_REVIEW_THRESHOLD = 0.5
MIN_CONFIDENCE_AUTOMATIC = 0.7
