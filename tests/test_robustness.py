"""Robustness fixes from the 39-claim stress test (F1-F6). Inputs are written to tmp_path only."""

import json
import os
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from test_consistency_fraud import CLAUSES, make_store

from vericlaim.arbiter import decide
from vericlaim.config import ATTACHMENT_ROOTS_ENV, DATA_DIR, SAMPLE_CLAIM, attachment_roots
from vericlaim.intake import load_claim, parse_input_date
from vericlaim.models import ErrorState
from vericlaim.orchestrator import run_claim

CID = "CLM-SYN-001"
# The synthetic incidents are in November 2026: processing on 2026-12-10 keeps them in the past.
PROCESSED = date(2026, 12, 10)


def _edit_syn(synthetic_copy: Path, edit: Callable[[dict[str, Any]], None]) -> Path:
    """Apply `edit` to CLM-SYN-001 in the synthetic copy; return the claims file."""
    path = synthetic_copy / "claims.json"
    claims = json.loads(path.read_text(encoding="utf-8"))
    edit(next(c for c in claims if c["claim_id"] == CID))
    path.write_text(json.dumps(claims), encoding="utf-8")
    return path


def _write_claim(folder: Path, data: dict[str, Any]) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "claim.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _sample() -> dict[str, Any]:
    return json.loads(SAMPLE_CLAIM.read_text(encoding="utf-8"))


def _states(result: Any) -> list[ErrorState]:
    return [e.state for e in result.errors]


# F1 - several repair estimates -------------------------------------------------------------


def _two_estimates(amount: float, issued: str) -> Any:
    second = {
        "ev-pdf-devis-2-estimate-amount": ("pdf", {"estimate_amount_eur": amount}),
        "ev-pdf-devis-2-estimate-date": ("pdf", {"estimate_date": issued}),
    }
    return make_store(_extra=second)


@pytest.mark.parametrize(
    ("amount", "issued"),
    [(1000, "2026-11-18"), (1050, "2026-11-18"), (1100, "2026-11-18"), (909.1, "2026-11-18")],
)
def test_agreeing_estimates_add_no_issue(amount: float, issued: str) -> None:
    # The first estimate is 1000 EUR on 2026-11-18; up to 10% apart (either way) still agrees.
    store = _two_estimates(amount, issued)
    assert not any("estimates_disagree" in i for i in store.consistency.issues)
    assert store.consistency.status == "consistent"
    assert decide(store, CLAUSES).rule_fired == "R7_covered"


@pytest.mark.parametrize(
    ("amount", "issued", "what"),
    [(1500, "2026-11-18", "amounts"), (1000, "2026-11-25", "dates"), (1101, "2026-11-20", "amounts")],
)
def test_conflicting_estimates_are_material_and_weighted(amount: float, issued: str, what: str) -> None:
    store = _two_estimates(amount, issued)
    issue = next(i for i in store.consistency.issues if "estimates_disagree" in i)
    assert issue.startswith("[material]") and what in issue
    for evidence_id in (
        "ev-pdf-estimate-amount",
        "ev-pdf-estimate-date",
        "ev-pdf-devis-2-estimate-amount",
        "ev-pdf-devis-2-estimate-date",
    ):
        assert evidence_id in issue
    assert store.consistency.status == "inconsistent"
    assert store.fraud.score == 0.30
    assert any(s.startswith("estimates_disagree (+0.30)") for s in store.fraud.signals)
    d = decide(store, CLAUSES)
    assert (d.route, d.rule_fired) == ("fraud_review", "R5_fraud_review")
    assert {"ev-pdf-estimate-amount", "ev-pdf-devis-2-estimate-amount"} <= set(d.citations)


def _second_estimate(synthetic_copy: Path, total: int) -> Path:
    (synthetic_copy.parent / "sample-claim" / "devis-2.txt").write_text(
        "DEVIS DE REPARATION\nZone: aile avant gauche\n"
        f"Montant total TTC: {total} EUR\nDate du devis: 2026-11-18\n",
        encoding="utf-8",
    )
    return _edit_syn(synthetic_copy, lambda c: c["attachments"].append("../sample-claim/devis-2.txt"))


def test_two_agreeing_estimate_files_stay_covered(synthetic_copy: Path, tmp_path: Path) -> None:
    claims = _second_estimate(synthetic_copy, 1900)  # 1850 vs 1900: 2.7% apart
    d = run_claim(claims, claim_id=CID, out_root=tmp_path / "out", processing_date=PROCESSED).decision
    assert (d.decision, d.route, d.eligible_amount_eur) == ("covered", "automatic", 1550)


def test_two_conflicting_estimate_files_go_to_fraud_review(synthetic_copy: Path, tmp_path: Path) -> None:
    claims = _second_estimate(synthetic_copy, 2600)
    res = run_claim(claims, claim_id=CID, out_root=tmp_path / "out", processing_date=PROCESSED)
    d = res.decision
    assert (d.decision, d.route, d.rule_fired) == ("undetermined", "fraud_review", "R5_fraud_review")
    assert "estimates_disagree" in {s.name for s in d.fraud_signals}
    assert {"ev-pdf-estimate-amount", "ev-pdf-devis-2-estimate-amount"} <= set(d.citations)


# F2 - inverted policy period ---------------------------------------------------------------


def test_inverted_policy_period_is_unknown_not_a_refusal(synthetic_copy: Path, tmp_path: Path) -> None:
    policies_path = synthetic_copy / "policies.json"
    policies = json.loads(policies_path.read_text(encoding="utf-8"))
    policies[0].update(effective_from="2026-12-31", effective_to="2026-01-01")
    policies_path.write_text(json.dumps(policies), encoding="utf-8")

    intake = load_claim(synthetic_copy / "claims.json", claim_id=CID, processing_date=PROCESSED)
    assert intake.claim is not None and intake.claim.policy is not None
    assert intake.claim.policy.effective_from is None and intake.claim.policy.effective_to is None
    assert any(w.startswith("invalid policy period") for w in intake.warnings)

    d = run_claim(
        synthetic_copy / "claims.json", claim_id=CID, out_root=tmp_path / "out", processing_date=PROCESSED
    ).decision
    assert (d.decision, d.route, d.rule_fired) == ("undetermined", "human_review", "R3_period_unknown")
    assert "C-01" in d.citations


# F3 - attachment path safety ----------------------------------------------------------------


@pytest.fixture
def outside_file(tmp_path: Path) -> Path:
    """A real, readable estimate outside every claim folder used below."""
    path = tmp_path / "elsewhere" / "secret-estimate.txt"
    path.parent.mkdir()
    path.write_text("Montant total TTC: 100 EUR\n", encoding="utf-8")
    return path


def _claim_with(folder: Path, attachment: str) -> Path:
    data = _sample()
    data["attachments"] = [{"type": "pdf", "path": attachment}]
    return _write_claim(folder, data)


@pytest.mark.parametrize("style", ["absolute", "dotdot"])
def test_attachment_outside_the_claim_folder_is_rejected_unread(
    tmp_path: Path, outside_file: Path, style: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    import vericlaim.intake as intake_module

    def _must_not_read(path: Path) -> str | None:
        raise AssertionError(f"read {path}")

    monkeypatch.setattr(intake_module, "_check_readable", _must_not_read)
    rel = str(outside_file) if style == "absolute" else "../elsewhere/secret-estimate.txt"
    result = load_claim(_claim_with(tmp_path / "claim", rel), allowed_roots=[], processing_date=PROCESSED)
    assert result.claim is not None and result.claim.attachments == []
    err = next(e for e in result.errors if "attachment outside the claim folder" in e.detail)
    assert err.state == ErrorState.INVALID_INPUT
    assert str(tmp_path) not in err.detail  # only the file name is reported


def test_outside_attachment_routes_to_human_review(tmp_path: Path, outside_file: Path) -> None:
    claim = _claim_with(tmp_path / "claim", "../elsewhere/secret-estimate.txt")
    d = run_claim(claim, out_root=tmp_path / "out", processing_date=PROCESSED).decision
    assert (d.route, d.rule_fired) == ("human_review", "R1_blocking_error")
    assert "invalid_input" in d.error_states


def test_allowed_root_accepts_an_outside_attachment(tmp_path: Path, outside_file: Path) -> None:
    claim = _claim_with(tmp_path / "claim", "../elsewhere/secret-estimate.txt")
    result = load_claim(claim, allowed_roots=[outside_file.parent], processing_date=PROCESSED)
    assert result.claim is not None
    assert [a.path.name for a in result.claim.attachments] == ["secret-estimate.txt"]
    assert not any("outside the claim folder" in e.detail for e in result.errors)


def test_a_sibling_folder_with_a_shared_prefix_is_not_inside_the_root(tmp_path: Path) -> None:
    (tmp_path / "allowed-but-not-this").mkdir()
    (tmp_path / "allowed-but-not-this" / "x.txt").write_text("Total: 1 EUR\n", encoding="utf-8")
    claim = _claim_with(tmp_path / "claim", "../allowed-but-not-this/x.txt")
    result = load_claim(claim, allowed_roots=[tmp_path / "allowed"], processing_date=PROCESSED)
    assert any("outside the claim folder" in e.detail for e in result.errors)


def test_attachment_roots_default_and_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv(ATTACHMENT_ROOTS_ENV, raising=False)
    assert attachment_roots() == ((DATA_DIR / "vehide").resolve(), (DATA_DIR / "sample-claim").resolve())
    monkeypatch.setenv(ATTACHMENT_ROOTS_ENV, f"data/vehide{os.pathsep}")
    assert attachment_roots() == ((DATA_DIR / "vehide").resolve(),)  # empty entries are ignored
    monkeypatch.setenv(ATTACHMENT_ROOTS_ENV, "")
    assert attachment_roots() == ()
    monkeypatch.setenv(ATTACHMENT_ROOTS_ENV, str(tmp_path))
    assert attachment_roots() == (tmp_path.resolve(),)


def test_shipped_datasets_still_load_with_the_default_roots(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(ATTACHMENT_ROOTS_ENV, raising=False)
    demo = DATA_DIR / "demo-photo-claims" / "claims.json"
    for path, cid in [
        (demo, "PHO-001"),
        (demo, "PHO-003"),
        (DATA_DIR / "synthetic-dataset" / "claims.json", CID),
    ]:
        result = load_claim(path, claim_id=cid, processing_date=PROCESSED)
        assert not any("outside the claim folder" in e.detail for e in result.errors), cid


def test_without_the_default_roots_the_demo_photos_are_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ATTACHMENT_ROOTS_ENV, "")
    result = load_claim(DATA_DIR / "demo-photo-claims" / "claims.json", claim_id="PHO-001")
    assert any("outside the claim folder" in e.detail for e in result.errors)


# F4 - declared amounts -----------------------------------------------------------------------


@pytest.mark.parametrize("amount", [float("inf"), float("-inf"), float("nan")])
def test_non_finite_amount_is_rejected(tmp_path: Path, amount: float) -> None:
    data = _sample()
    data["incident"]["estimated_amount_eur"] = amount  # json.dumps writes Infinity / NaN
    result = load_claim(_write_claim(tmp_path / "c", data), processing_date=PROCESSED)
    assert result.status == "rejected"
    assert result.errors[-1].state == ErrorState.INVALID_INPUT
    assert "finite" in result.errors[-1].detail


def test_overflowing_amount_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "claim.json"
    text = json.dumps(_sample()).replace('"estimated_amount_eur": 1850', '"estimated_amount_eur": 1e400')
    path.write_text(text, encoding="utf-8")
    result = load_claim(path, processing_date=PROCESSED)
    assert result.status == "rejected" and "finite" in result.errors[-1].detail


def test_zero_amount_is_missing_and_goes_to_review(synthetic_copy: Path, tmp_path: Path) -> None:
    claims = _edit_syn(synthetic_copy, lambda c: c.update(estimated_amount_eur=0))
    intake = load_claim(claims, claim_id=CID, processing_date=PROCESSED)
    assert intake.claim is not None and intake.claim.declared_amount_eur is None
    assert "declared amount is 0, treated as missing" in intake.warnings
    assert ErrorState.NEEDS_HUMAN_REVIEW in _states(intake)
    d = run_claim(claims, claim_id=CID, out_root=tmp_path / "out", processing_date=PROCESSED).decision
    assert (d.decision, d.route, d.rule_fired) == ("undetermined", "human_review", "R1_blocking_error")


# F5 - incident date in the future ---------------------------------------------------------


def test_incident_after_the_declaration_is_invalid(tmp_path: Path) -> None:
    data = _sample()  # declared_at 2026-11-18T09:30:00Z
    data["incident"]["date"] = "2026-11-19"
    result = load_claim(_write_claim(tmp_path / "c", data), processing_date=PROCESSED)
    err = next(e for e in result.errors if e.detail.startswith("incident date in the future"))
    assert err.state == ErrorState.INVALID_INPUT and "declaration date 2026-11-18" in err.detail


def test_incident_on_the_declaration_day_is_fine(tmp_path: Path) -> None:
    data = _sample()
    data["incident"]["date"] = "2026-11-18"
    result = load_claim(_write_claim(tmp_path / "c", data), processing_date=PROCESSED)
    assert not any("future" in e.detail for e in result.errors)


def test_incident_after_the_processing_date_goes_to_review(synthetic_copy: Path, tmp_path: Path) -> None:
    claims = synthetic_copy / "claims.json"  # CLM-SYN-001 incident: 2026-11-17
    before = load_claim(claims, claim_id=CID, processing_date=date(2026, 11, 16))
    err = next(e for e in before.errors if e.detail.startswith("incident date in the future"))
    assert err.state == ErrorState.INVALID_INPUT and "processing date 2026-11-16" in err.detail
    same_day = load_claim(claims, claim_id=CID, processing_date=date(2026, 11, 17))
    assert not any("future" in e.detail for e in same_day.errors)

    d = run_claim(
        claims, claim_id=CID, out_root=tmp_path / "out", processing_date=date(2026, 11, 16)
    ).decision
    assert (d.route, d.rule_fired) == ("human_review", "R1_blocking_error")
    assert "invalid_input" in d.error_states


# F6 - date formats at intake --------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2026-11-15", date(2026, 11, 15)),
        ("2026-11-15T09:30:00", date(2026, 11, 15)),
        ("2026-11-15T23:30:00Z", date(2026, 11, 15)),
        ("2026-11-15T23:30:00+05:00", date(2026, 11, 15)),  # the date as written, no tz shift
        ("15/11/2026", date(2026, 11, 15)),
        ("15-11-2026", date(2026, 11, 15)),
        (" 05/01/2026 ", date(2026, 1, 5)),  # day first: 5 January, not 1 May
        ("5/1/2026", date(2026, 1, 5)),
    ],
)
def test_accepted_date_formats(raw: str, expected: date) -> None:
    assert parse_input_date(raw) == expected


@pytest.mark.parametrize(
    "raw",
    ["2026-02-30", "30/02/2026", "31-04-2026", "15/11-2026", "11/15/2026", "Nov 15 2026", "2026-11-15 x", ""],
)
def test_rejected_date_formats(raw: str) -> None:
    assert parse_input_date(raw) is None


def test_day_first_incident_and_policy_dates_load(tmp_path: Path) -> None:
    data = _sample()
    data["incident"]["date"] = "17/11/2026"
    data["policy"].update(effective_from="01-01-2026", effective_to="2026-12-31T00:00:00Z")
    result = load_claim(_write_claim(tmp_path / "c", data), processing_date=PROCESSED)
    assert result.claim is not None
    assert result.claim.incident_date == date(2026, 11, 17)
    assert result.claim.policy is not None
    assert (result.claim.policy.effective_from, result.claim.policy.effective_to) == (
        date(2026, 1, 1),
        date(2026, 12, 31),
    )


def test_impossible_incident_date_is_rejected(tmp_path: Path) -> None:
    data = _sample()
    data["incident"]["date"] = "2026-02-30"
    result = load_claim(_write_claim(tmp_path / "c", data), processing_date=PROCESSED)
    assert result.status == "rejected" and "incident.date" in result.errors[-1].detail


def test_impossible_policy_date_is_ignored_with_a_warning(tmp_path: Path) -> None:
    data = _sample()
    data["policy"].update(effective_from="30/02/2026", effective_to="2026-12-31")
    result = load_claim(_write_claim(tmp_path / "c", data), processing_date=PROCESSED)
    assert result.claim is not None and result.claim.policy is not None
    assert result.claim.policy.effective_from is None
    assert any("unparseable policy date effective_from" in w for w in result.warnings)
