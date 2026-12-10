"""Central configuration. Every path can be overridden with an environment variable,
so the app runs offline from a local models/ directory or a custom HF cache."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _path(env: str, default: Path) -> Path:
    return Path(os.environ.get(env, str(default))).expanduser()


MODELS_DIR = _path("VERICLAIM_MODELS_DIR", ROOT / "models")
DOC_MODEL_ID = "AyoubChLin/XLM-RoBERTa-CompanyDocs-v2"
DOC_MODEL_DIR = _path("VERICLAIM_DOC_MODEL_DIR", MODELS_DIR / "XLM-RoBERTa-CompanyDocs-v2")
DAMAGE_MODEL = _path("VERICLAIM_DAMAGE_MODEL", MODELS_DIR / "damage" / "best.pt")
# Second damage detector (YOLO11m trained on CarDD, MIT). Both run; agreement = stronger evidence.
DAMAGE_MODEL_2 = _path("VERICLAIM_DAMAGE_MODEL_2", MODELS_DIR / "damage" / "yolo11m-cardd.pt")
# Third damage detector: YOLO11m fine-tuned on CarDD + clean-car negatives (HF shanexf/car-damage-yolo11m-ft,
# val mAP50 0.924, 4 % false alarms on clean cars). Preferred when present.
DAMAGE_MODEL_3 = _path("VERICLAIM_DAMAGE_MODEL_3", MODELS_DIR / "damage" / "yolo11m-cardd-ft.pt")
PARTS_MODEL = _path("VERICLAIM_PARTS_MODEL", MODELS_DIR / "carparts" / "yolo11n-carparts-seg.pt")

DATA_DIR = ROOT / "data"
SYNTHETIC_DIR = DATA_DIR / "synthetic-dataset"
CONTRACT_PATH = SYNTHETIC_DIR / "contracts" / "auto-policy-synthetic.md"
POLICIES_PATH = SYNTHETIC_DIR / "policies.json"
SCHEMA_PATH = ROOT / "contracts" / "evidence-store.schema.json"

STATE_DB = _path("VERICLAIM_STATE_DB", ROOT / "var" / "vericlaim.sqlite3")
UPLOAD_DIR = _path("VERICLAIM_UPLOAD_DIR", ROOT / "var" / "uploads")

OCR_LANGS = os.environ.get("VERICLAIM_OCR_LANGS", "fra+eng")

# Thresholds (documented in docs/DECISIONS.md)
DOC_QUOTE_MIN_PROB = float(os.environ.get("VERICLAIM_DOC_QUOTE_MIN_PROB", "0.80"))
DAMAGE_CONF = float(os.environ.get("VERICLAIM_DAMAGE_CONF", "0.25"))
PARTS_CONF = float(os.environ.get("VERICLAIM_PARTS_CONF", "0.30"))
BLUR_MIN_VAR = float(os.environ.get("VERICLAIM_BLUR_MIN_VAR", "60"))
FRAUD_REVIEW_THRESHOLD = float(os.environ.get("VERICLAIM_FRAUD_THRESHOLD", "0.50"))
AMOUNT_TOLERANCE = 0.10  # +-10% between declared amount and estimate is tolerated

# Fields that stay under human control (never auto-filled by the system).
HUMAN_CONTROLLED_FIELDS = ("vehicle_model", "damaged_area", "claimed_amount_eur", "quotation_date")
