"""Les citations soutiennent-elles la conclusion ? (vericlaim/validators/support.py)"""
import pytest

from evaluation.run_synthetic import load_synthetic
from vericlaim.config import SYNTHETIC_DIR
from vericlaim.orchestrator import process_claim
from vericlaim.validators.support import check_support


@pytest.fixture(scope="module")
def results():
    claims, policies, _ = load_synthetic()
    return {c["claim_id"]: process_claim(c, policies, SYNTHETIC_DIR, use_dense=False) for c in claims}


@pytest.mark.parametrize("cid", ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"])
def test_official_citations_all_support_the_decision(results, cid):
    r = results[cid]
    rows = check_support(r.decision, r.store.evidences)
    assert rows and all(x["soutient"] for x in rows), rows


def test_contrary_citation_is_flagged(results):
    """Une acceptation qui cite une photo sans dommage, ou une clause d'exclusion, est signalee."""
    r = results["CLM-SYN-002"]                      # photo du pare-chocs : aucun dommage visible
    fake = r.decision.model_copy(update={"decision": "covered", "route": "automatic",
                                         "citations": ["ev-image-damage-front-bumper-clear", "C-02", "C-01"]})
    rows = {x["citation"]: x for x in check_support(fake, r.store.evidences)}
    assert rows["ev-image-damage-front-bumper-clear"]["statut"] == "contredit"
    assert rows["C-02"]["statut"] == "contredit"
    assert rows["C-01"]["statut"] == "soutient"


def test_unknown_citation_never_supports(results):
    r = results["CLM-SYN-001"]
    fake = r.decision.model_copy(update={"citations": ["ev-invente-123"]})
    assert check_support(fake, r.store.evidences)[0]["statut"] == "contredit"
