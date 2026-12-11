"""eval/fraud_sensitivity.py (D-21): settings grid, flips against the frozen baseline, metrics, no side effects."""

import copy
import importlib.util
import json
import shutil

from tests.conftest import KIT, ROOT, kit_claims
from vericlaim.fraud import aggregator

spec = importlib.util.spec_from_file_location("fraud_sensitivity", ROOT / "eval" / "fraud_sensitivity.py")
fs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fs)


def _setting(report, sid):
    return next(s for s in report["settings"] if s["id"] == sid)


def test_public4_grid_and_stability(tmp_path):
    frozen = (dict(aggregator.WEIGHTS), dict(aggregator.THRESHOLDS))
    out = fs.main(["--out", str(tmp_path / "s.json")])
    report = json.loads(out.read_text(encoding="utf-8"))
    assert (dict(aggregator.WEIGHTS), dict(aggregator.THRESHOLDS)) == frozen  # restored after the sweep
    assert report["summary"]["weight_settings"] == 2 * len(aggregator.WEIGHTS)
    assert report["summary"]["threshold_settings"] == 36  # medium < high on 0.20..0.60
    base = _setting(report, "baseline")["metrics"]
    assert (base["precision"], base["recall"], base["route_accuracy"], base["invalid_citations"]) == (1, 1, 1, 0)
    assert report["summary"]["weight_settings_with_flips"] == 0  # kit decisions are not on a knife edge
    assert sum(s["kind"] == "thresholds" and s.get("is_frozen") for s in report["settings"]) == 1


def test_borderline_case_flips_and_is_reported(tmp_path):
    """SYN-001 with a 2900 EUR estimate: amount ratio 1.57 -> score ~0.31, medium -> human review at the frozen
    thresholds; with high = 0.30 it becomes a fraud review, and the report says so."""
    split = tmp_path / "split"
    (split / "files").mkdir(parents=True)
    claim = copy.deepcopy(next(c for c in kit_claims() if c["claim_id"] == "CLM-SYN-001"))
    for p in claim["attachments"]:
        shutil.copy((KIT / p).resolve(), split / "files")
    claim.update(claim_id="CLM-B-001", estimated_amount_eur=2900,
                 attachments=[f"files/{p.rsplit('/', 1)[-1]}" for p in claim["attachments"]])
    (split / "claims.json").write_text(json.dumps([claim]), encoding="utf-8")
    shutil.copy(KIT / "policies.json", split / "policies.json")
    label = {"claim_id": "CLM-B-001", "coverage_decision": "undetermined", "route": "fraud_review",
             "fraud_risk": "medium", "is_fraud_scenario": True}
    (split / "labels.json").write_text(json.dumps([label]), encoding="utf-8")

    report = fs.run(str(split))
    base = _setting(report, "baseline")
    assert report["baseline_outcomes"]["CLM-B-001"]["route"] == "human_review"
    assert base["metrics"]["recall"] == 0
    low = _setting(report, "thresholds:0.20/0.30")
    assert low["n_flips"] == 1 and low["flips"][0]["to"] == "undetermined/fraud_review"
    assert low["metrics"]["recall"] == 1 and low["metrics"]["invalid_citations"] == 0
    assert _setting(report, "weight:amount_inflation:+20%")["n_flips"] == 0  # 0.72 x 0.52 stays under 0.50
