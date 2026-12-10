from pathlib import Path

import pytest
from pydantic import ValidationError

from vericlaim import review

APP = Path(__file__).resolve().parent.parent / "app" / "portal.py"


def _review(**kw) -> review.Review:
    base = dict(claim_id="CLM-TST-005", reviewer="Ana", verdict="more_info", note="Estimate still missing.",
                pipeline_decision="undetermined", pipeline_route="human_review")
    return review.Review(**{**base, **kw})


def test_record_and_latest(tmp_path):
    log = tmp_path / "reviews.jsonl"
    review.record(_review(), log)
    review.record(_review(verdict="covered", amount_eur=1200, note="Estimate received by email."), log)
    review.record(_review(claim_id="CLM-TST-009", verdict="not_covered", note="Confirmed staged claim."), log)
    assert len(review.load(log)) == 3  # append-only: history is kept
    latest = review.latest(review.load(log))
    assert latest["CLM-TST-005"].verdict == "covered" and latest["CLM-TST-005"].amount_eur == 1200


@pytest.mark.parametrize("bad", [dict(note=""), dict(reviewer=" "), dict(verdict="covered"),
                                 dict(verdict="not_covered", amount_eur=100), dict(verdict="maybe")])
def test_invalid_reviews_rejected(bad):
    with pytest.raises(ValidationError):
        _review(**bad)


def test_queue_rule():
    assert review.needs_review({"route": "fraud_review"}) and not review.needs_review({"route": "automatic"})


def test_portal_runs_and_saves_a_review(tmp_path, monkeypatch):
    testing = pytest.importorskip("streamlit.testing.v1")
    monkeypatch.setenv("VERICLAIM_MOCK", "1")
    monkeypatch.setenv("VERICLAIM_REVIEWS", str(tmp_path / "reviews.jsonl"))
    at = testing.AppTest.from_file(str(APP), default_timeout=120).run()
    assert not at.exception
    at.text_input(key="reviewer").input("Ana")
    at.text_area(key="note").input("Asked the garage for the estimate.")
    at.radio(key="verdict").set_value("more_info")
    at.button[0].click().run()
    assert not at.exception
    saved = review.load(tmp_path / "reviews.jsonl")
    assert len(saved) == 1 and saved[0].verdict == "more_info" and saved[0].reviewer == "Ana"
