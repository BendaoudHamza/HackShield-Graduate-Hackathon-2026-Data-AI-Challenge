import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from vericlaim.config import DAMAGE_MODEL, DOC_MODEL_DIR, SYNTHETIC_DIR  # noqa: E402

HAS_DOC_MODEL = (DOC_MODEL_DIR / "config.json").exists()
HAS_VISION = DAMAGE_MODEL.exists()
needs_doc_model = pytest.mark.skipif(not HAS_DOC_MODEL, reason="run scripts/download_models.py first")
needs_vision = pytest.mark.skipif(not HAS_VISION, reason="models/damage/best.pt missing")


class FakeClassifier:
    """Stands in for the XLM-R service in unit tests (returns 'quote' for automotive text)."""
    def __init__(self):
        from vericlaim.doc_classifier import DocumentClassifierService
        self.svc = DocumentClassifierService(predictor=lambda t: [("quote", 0.99), ("invoice", 0.01)]
                                             if "devis" in t.lower() else [("receipt", 0.9), ("quote", 0.1)])

    def classify_text(self, *a, **k):
        return self.svc.classify_text(*a, **k)


@pytest.fixture
def claims():
    return {c["claim_id"]: c for c in json.loads((SYNTHETIC_DIR / "claims.json").read_text())}


@pytest.fixture
def fast_pipeline(tmp_path):
    """Pipeline with a fake classifier (SVG attachments need no vision model)."""
    from vericlaim.pipeline import Pipeline
    from vericlaim.storage import CaseStore
    from vericlaim.vision import DamageAnalyzer
    return Pipeline(classifier=FakeClassifier(), analyzer=DamageAnalyzer(), case_store=CaseStore(tmp_path / "t.db"))
