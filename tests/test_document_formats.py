"""Document extractor: amount, total-label and date formats; never guesses."""

from datetime import date
from pathlib import Path

import pytest

from vericlaim.agents import DocumentAgent
from vericlaim.agents.document import find_estimate_date, find_total, parse_amount, parse_doc_date
from vericlaim.config import SAMPLE_CLAIM
from vericlaim.intake import load_claim
from vericlaim.models import ErrorState


def total(text: str) -> float | None:
    field = find_total(text)
    return parse_amount(field.value) if field else None


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("Montant total TTC: 1850 EUR", 1850),
        ("Total TTC : 1 850 EUR", 1850),
        ("Total TTC: 1.850,00 EUR", 1850),
        ("Total amount: 1,850.00 EUR", 1850),
        ("A regler: EUR 1 850,00", 1850),
        ("À régler : 1 850,00 €", 1850),
        ("Net a payer : 1850 €", 1850),
        ("Net à payer: 2 140,50 euros", 2140.5),
        ("Grand total: EUR 2,140.00", 2140),
        ("Amount due: 980.50 EUR", 980.5),
        ("Total: 1850", 1850),
        ("Total TTC        |     | 1 850,00", 1850),
        ("Montant total TTC: 550,00 EUR", 550),
    ],
)
def test_amount_and_label_formats(line: str, expected: float) -> None:
    assert total(f"DEVIS\nReference: X-1\n{line}\n") == expected


def test_most_specific_label_wins_and_pre_tax_lines_are_ignored() -> None:
    text = "Sous-total: 1 000,00 EUR\nTotal HT: 1 541,67 EUR\nTVA 20%: 308,33 EUR\nTotal TTC: 1 850,00 EUR\n"
    assert total(text) == 1850
    assert total("Total TTC: 1 850,00 EUR\nNet a payer: 1 350,00 EUR (acompte deduit)\n") == 1350


def test_percentages_are_not_amounts() -> None:
    assert total("Total TTC (TVA 20%): 1 200,00 EUR") == 1200


@pytest.mark.parametrize(
    "text",
    [
        "Pieces: 1 018,50 EUR\nMain d'oeuvre: 831,50 EUR\n",  # no total label: never sum or guess
        "Total HT: 1 541,67 EUR\n",  # pre-tax only
        "Total TTC: a definir\n",  # label without an amount
        "",
    ],
)
def test_no_reliable_total_returns_none(text: str) -> None:
    assert find_total(text) is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2026-11-18", date(2026, 11, 18)),
        ("18/11/2026", date(2026, 11, 18)),
        ("18.11.2026", date(2026, 11, 18)),
        ("18 novembre 2026", date(2026, 11, 18)),
        ("1er décembre 2026", date(2026, 12, 1)),
        ("3 février 2026", date(2026, 2, 3)),
        ("21 Nov 2026", date(2026, 11, 21)),
        ("21 November 2026", date(2026, 11, 21)),
        ("Nov 21, 2026", date(2026, 11, 21)),
        ("31/02/2026", None),
        ("18 brumaire 2026", None),
    ],
)
def test_date_formats(raw: str, expected: date | None) -> None:
    assert parse_doc_date(raw) == expected


@pytest.mark.parametrize(
    ("text", "expected", "label"),
    [
        ("Date du devis: 2026-11-18\n", "2026-11-18", "date"),
        ("Estimate date: 18/11/2026\n", "2026-11-18", "date"),
        ("Dossier DEV-4822 du 05/05/2026\nA regler: EUR 2 295,00\n", "2026-05-05", "only date in document"),
        ("Devis etabli le 18 novembre 2026 pour des travaux.\n", "2026-11-18", "only date in document"),
        ("Sinistre du 10/11/2026\nDate: 18/11/2026\n", "2026-11-18", "date"),
    ],
)
def test_estimate_date_selection(text: str, expected: str, label: str) -> None:
    field = find_estimate_date(text)
    assert field is not None and (field.value, field.label) == (expected, label)


def test_two_unlabelled_dates_are_not_guessed() -> None:
    assert find_estimate_date("Sinistre du 10/11/2026, passage au garage le 18/11/2026\n") is None


def _agent_on(sample_dir: Path, content: str) -> dict:
    (sample_dir / "repair-estimate.txt").write_text(content, encoding="utf-8")
    claim = load_claim(sample_dir / "claim.json").claim
    assert claim is not None
    result = DocumentAgent().run(claim)
    return {"result": result, "evs": {e.evidence_id: e for e in result.evidences}}


def test_v1_unusual_layout_is_now_extracted(sample_dir_copy: Path) -> None:
    """The layout that failed in evaluation v1 (reference document HID-007)."""
    out = _agent_on(
        sample_dir_copy,
        "GARAGE SYNTHETIQUE - PROPOSITION DE REPARATION\nDossier DEV-4822 du 05/05/2026\n"
        "Travaux prevus sur capot\nA regler: EUR 2 295,00\n",
    )
    assert out["result"].status.status == "ok"
    assert out["evs"]["ev-pdf-estimate-amount"].attributes["estimate_amount_eur"] == 2295
    assert out["evs"]["ev-pdf-estimate-date"].attributes["estimate_date"] == "2026-05-05"
    assert out["evs"]["ev-pdf-estimate-amount"].attributes["includes_vat"] is False


def test_unlabelled_amounts_still_fail_extraction(sample_dir_copy: Path) -> None:
    out = _agent_on(sample_dir_copy, "Pieces 1 018,50\nMain d'oeuvre 831,50\n")
    assert out["result"].status.status == "failed"
    assert [e.state for e in out["result"].status.errors] == [ErrorState.EXTRACTION_FAILED]
    assert "ev-pdf-estimate-amount" not in out["evs"]


def test_dev_estimate_unchanged() -> None:
    claim = load_claim(SAMPLE_CLAIM).claim
    assert claim is not None
    evs = {e.evidence_id: e for e in DocumentAgent().run(claim).evidences}
    assert evs["ev-pdf-estimate-amount"].attributes["estimate_amount_eur"] == 1850
    assert evs["ev-pdf-estimate-amount"].attributes["includes_vat"] is True
    assert evs["ev-pdf-estimate-date"].attributes["estimate_date"] == "2026-11-18"
