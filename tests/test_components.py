"""Tests unitaires des briques : contrat, extraction, zones, fraude."""

import pytest

from vericlaim.contract import ContractRetriever, parse_contract
from vericlaim.orchestrator import DEFAULT_CONTRACT
from vericlaim.text_utils import extract_zones, infer_incident_type, zones_compatible


def test_contract_has_five_clauses():
    assert [c.clause_id for c in parse_contract(DEFAULT_CONTRACT)] == ["C-01", "C-02", "C-03", "C-04", "C-05"]


@pytest.mark.parametrize("issue,clause", [
    ("coverage", "C-01"), ("exclusion_mechanical", "C-02"), ("evidence_requirement", "C-03"),
    ("fraud_review", "C-04"), ("deductible", "C-05"),
])
def test_retrieval_finds_right_clause(issue, clause):
    hit = ContractRetriever.from_file(DEFAULT_CONTRACT).for_issue(issue)
    assert hit is not None and hit.clause_id == clause


def test_retrieval_on_another_contract(tmp_path):
    p = tmp_path / "contrat.md"
    p.write_text("## Clause X-1 - Franchise\nLa franchise (deductible) est deduite du montant eligible.\n"
                 "## Clause X-2 - Vol\nLe vol du vehicule est couvert.\n", encoding="utf-8")
    assert ContractRetriever.from_file(p).for_issue("deductible").clause_id == "X-1"


@pytest.mark.parametrize("text,zones", [
    ("portiere avant gauche", {"left"}),
    ("Lateral impact while parking.", {"side"}),
    ("Front impact at low speed.", {"front"}),
    ("Vue arriere", {"rear"}),
])
def test_zone_extraction(text, zones):
    assert extract_zones(text) == zones


def test_zone_compatibility():
    assert zones_compatible({"side"}, {"left"})
    assert not zones_compatible({"front"}, {"rear"})
    assert zones_compatible(set(), {"rear"})


@pytest.mark.parametrize("text,itype", [
    ("Engine failure without a collision.", "mechanical_failure"),
    ("Choc lateral gauche lors d'une manoeuvre", "collision"),
    ("Vehicule vole sur le parking", "theft"),
])
def test_incident_inference(text, itype):
    assert infer_incident_type(text) == itype


def test_document_agent_pdf(tmp_path):
    pypdf = pytest.importorskip("pypdf")  # noqa: F841
    from vericlaim.agents import document_agent
    from vericlaim.models import Attachment

    txt = tmp_path / "f.txt"
    txt.write_text("FACTURE\nReference: F-9\nZone: pare-chocs arriere\nTotal TTC: 1 234,50 EUR\n"
                   "Date du devis: 12/11/2026\n", encoding="utf-8")
    evs, issues = document_agent.run([Attachment(kind="text", path=str(txt))])
    by_kind = {e.attributes["kind"]: e for e in evs}
    assert by_kind["estimate_amount"].attributes["amount_eur"] == 1234.5
    assert by_kind["estimate_date"].attributes["date"] == "2026-11-12"
    assert by_kind["estimate_zone"].attributes["zones"] == ["rear"]
    assert issues == []


# --- regressions trouvees sur le split dev (docs/EVALUATION_LOG.md)

def test_feux_arriere_is_not_fire():
    assert infer_incident_type("Ma voiture a ete emboutie a l'arret, hayon et feux arriere.") == "collision"


def test_percute_is_collision():
    assert infer_incident_type("Un vehicule a percute ma voiture.") == "collision"


def test_late_declaration_is_not_blocking(pipeline, make_claim):
    d = pipeline.run_file(make_claim({"declared_at": "2027-01-20T10:00:00Z"})).decision
    assert d.decision == "covered" and d.route == "automatic"
    assert any("late_declaration" in s for s in d.fraud_signals)
