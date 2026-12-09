"""Decision finale : 4 cas attendus, perturbations et citations."""
import json

import jsonschema
import pytest

from vericlaim.loader import REPO_ROOT, load_claims, load_expected, load_policies
from vericlaim.orchestrator import DEFAULT_AGENTS, build_store, build_store_for, make_context
from vericlaim.pipeline import decide, run_claim

EXPECTED = load_expected()
CLAIMS = {c.claim_id: c for c in load_claims()}


def _perturbed(**changes):
    claim = CLAIMS["CLM-SYN-001"].model_copy(update=changes)
    return decide(build_store(make_context(claim, load_policies())))


@pytest.mark.parametrize("claim_id", sorted(EXPECTED))
def test_cas_attendus(claim_id, tmp_path):
    d, e = run_claim(claim_id, tmp_path, use_llm=False), EXPECTED[claim_id]
    assert (d.decision, d.route) == (e.coverage_decision, e.route)
    assert set(e.required_citations) <= set(d.citations)
    schema = json.loads((REPO_ROOT / "contracts" / "evidence-store.schema.json").read_text(encoding="utf-8"))
    jsonschema.validate(json.loads((tmp_path / claim_id / "evidence_store.json").read_text(encoding="utf-8")), schema)


def test_montant_declare_gonfle_et_devis_anterieur_vont_en_revue_fraude():
    claim = CLAIMS["CLM-SYN-001"]
    incident = claim.incident.model_copy(update={"date": claim.incident.date.replace(day=25)})
    assert _perturbed(estimated_amount_eur=9000, incident=incident).route == "fraud_review"


def test_police_inconnue():
    d = _perturbed(policy_id="X")
    assert (d.route, d.error_state) == ("human_review", "invalid_input")


def test_type_inconnu_ne_donne_pas_un_refus():
    incident = CLAIMS["CLM-SYN-001"].incident.model_copy(update={"type": "fire"})
    d = _perturbed(incident=incident)
    assert (d.decision, d.route) == ("undetermined", "human_review")


def test_agent_en_panne_ne_donne_pas_un_refus():
    def boom(ctx):
        raise RuntimeError("panne")

    agents = [(n, boom if n == "policy" else a) for n, a in DEFAULT_AGENTS]
    d = decide(build_store(make_context(CLAIMS["CLM-SYN-001"], load_policies()), agents))
    assert (d.decision, d.error_state) == ("undetermined", "extraction_failed")


def _llm(text, citations):
    return lambda prompt: json.dumps({"explanation": text, "citations": citations})


def test_llm_valide_redige_sans_changer_la_decision():
    d = decide(build_store_for("CLM-SYN-001"), _llm("Couvert (C-01).", ["C-01"]))
    assert d.explanation == "Couvert (C-01)." and d.decision == "covered" and d.route == "automatic"


@pytest.mark.parametrize("text,cites", [("Ok.", ["ev-invente"]), ("Voir C-99.", ["C-01"])])
def test_citation_inventee_rejetee(text, cites):
    d = decide(build_store_for("CLM-SYN-001"), _llm(text, cites))
    assert (d.error_state, d.route, d.eligible_amount_eur) == ("citation_invalid", "human_review", None)
    assert "ev-invente" not in d.citations and "C-99" not in d.explanation


def test_llm_indisponible_utilise_le_gabarit():
    def down(prompt):
        raise TimeoutError

    d = decide(build_store_for("CLM-SYN-001"), down)
    assert d.route == "automatic" and "1550" in d.explanation
