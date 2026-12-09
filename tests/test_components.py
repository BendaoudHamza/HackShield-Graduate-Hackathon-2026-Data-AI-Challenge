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


# --- extraction structurelle (phase 4)
from vericlaim.agents.document_agent import find_amount, find_date, find_zone, parse_amount  # noqa: E402


@pytest.mark.parametrize("raw,value", [
    ("1850", 1850), ("1850.00", 1850), ("1 850,00", 1850), ("1.850,00", 1850), ("1,850.00", 1850),
    ("12 345,6", 12345.6), ("999,5", 999.5), ("2.300", 2300),
])
def test_parse_amount_formats(raw, value):
    assert parse_amount(raw) == value


def test_amount_prefers_ttc_over_ht_and_vat():
    txt = "Main d'oeuvre 400 EUR\nTotal HT : 1 000,00 EUR\nTVA 20 % : 200,00 EUR\nTotal TTC : 1 200,00 EUR"
    assert find_amount(txt)[0] == 1200


def test_amount_currency_before_number():
    assert find_amount("Somme a regler EUR 730.50")[0] == 730.5


def test_amount_fallback_largest_with_low_confidence():
    value, _, conf = find_amount("Peinture 300 EUR\nCarrosserie 900 EUR")
    assert value == 900 and conf < 0.7


def test_amount_ignores_deposit_only():
    assert find_amount("Acompte verse : 200 EUR") is None


@pytest.mark.parametrize("line,iso", [
    ("Date : 03/02/2026", "2026-02-03"), ("emis le 1er mars 2026", "2026-03-01"),
    ("Issued March 4, 2026", "2026-03-04"), ("le 5 sept. 2026", "2026-09-05"), ("2026-07-09", "2026-07-09"),
])
def test_date_formats(line, iso):
    assert find_date(line)[0].isoformat() == iso


def test_date_prefers_labelled_line():
    txt = "Garantie valable jusqu'au 01/01/2028\nDate du document : 10/10/2026"
    assert find_date(txt)[0].isoformat() == "2026-10-10"


def test_zone_fallback_without_label():
    txt = "DEVIS\nReparation portiere arriere droite\nTotal 500 EUR"
    _, zones, _, conf = find_zone(txt)
    assert zones == ["right"] and conf < 0.9  # portiere arriere droite = cote droit


def test_image_negation_wins():
    from vericlaim.agents.image_agent import NO_DAMAGE  # noqa: F401
    from vericlaim.text_utils import normalize

    t = normalize("Aucun choc visible sur le pare-chocs")
    assert any(k in t for k in NO_DAMAGE)


@pytest.mark.parametrize("text,zones", [
    ("left rear door", {"left"}),                 # regression CLM-TEST-049
    ("portiere arriere droite", {"right"}),
    ("portiere avant gauche", {"left"}),
    ("pare-chocs arriere gauche", {"left", "rear"}),  # piece de face arriere, cote gauche
    ("phare avant droit", {"right", "front"}),
    ("rear bumper", {"rear"}),
])
def test_zone_rule_is_symmetric(text, zones):
    assert extract_zones(text) == zones


def test_left_rear_door_vs_rear_bumper_is_a_mismatch():
    assert not zones_compatible(extract_zones("left rear door"), extract_zones("rear bumper"))


# --- bug sous-chaine (test-v2 : "panne" dans "panneau") et famille associee
from vericlaim.agents.image_agent import DAMAGE, NO_DAMAGE as _NO_DMG  # noqa: E402
from vericlaim.text_utils import find_keywords, has_keyword  # noqa: E402


@pytest.mark.parametrize("text,itype", [
    ("Choc contre un muret en manoeuvrant, panneau lateral droit abime.", "collision"),  # V2-001
    ("I misjudged a bollard and scraped the panneau lateral droit.", "collision"),      # V2-079
    ("Ma voiture electrique a ete percutee au feu rouge.", "collision"),
    ("Panne electrique, le vehicule ne demarre plus.", "mechanical_failure"),
    ("Pannes repetees du moteur.", "mechanical_failure"),
])
def test_incident_whole_word_matching(text, itype):
    assert infer_incident_type(text) == itype


def test_dent_not_found_in_accident():
    assert not has_keyword("Photo prise apres l'accident", DAMAGE)


def test_choc_not_found_in_pare_chocs():
    assert not has_keyword("Vue du pare-chocs avant", DAMAGE)
    assert has_keyword("Choc visible sur le pare-chocs avant", DAMAGE)


def test_declared_stems_still_match():
    assert find_keywords("vehicule percutee et emboutie", ["percut*", "embout*"]) == ["percut*", "embout*"]
    assert has_keyword("Scratched and dented door", DAMAGE)


def test_negation_first():
    assert has_keyword("Pare-chocs : aucun dommage", _NO_DMG)
