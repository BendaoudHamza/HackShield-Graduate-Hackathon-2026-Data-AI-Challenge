"""Une contradiction materielle seule (date ou montant) demande une revue fraude (C-04)."""
from datetime import date

import pytest

from vericlaim.loader import load_claims, load_policies
from vericlaim.orchestrator import build_store, make_context
from vericlaim.pipeline import decide


def _decision(claim_id="CLM-SYN-001", incident_date=None, **changes):
    claim = {c.claim_id: c for c in load_claims()}[claim_id]
    if incident_date:
        changes["incident"] = claim.incident.model_copy(update={"date": incident_date})
    return decide(build_store(make_context(claim.model_copy(update=changes), load_policies())))


@pytest.mark.parametrize("changes", [{"incident_date": date(2026, 11, 20)}, {"estimated_amount_eur": 7500}])
def test_une_seule_contradiction_materielle_suffit(changes):
    d = _decision(**changes)
    assert d.route == "fraud_review" and d.decision == "undetermined" and "C-04" in d.citations


def test_petit_ecart_de_montant_reste_automatique():
    assert _decision(estimated_amount_eur=2000).route == "automatic"


def test_sinistre_exclu_avec_ancien_devis_reste_un_refus():
    d = _decision("CLM-SYN-004")
    assert (d.decision, d.route, d.fraud_score) == ("not_covered", "automatic", 0.0)
