"""Vision module, fraud v2 signals and the VehiDE evaluation plumbing, on a procedural mini-VehiDE (NOT real data)."""
import copy
import json
import sys

import pytest

pytest.importorskip("PIL")
try:
    from sklearn.metrics import f1_score  # noqa: F401  (training only; some PCs block sklearn's compiled DLLs)
    HAVE_SKLEARN = True
except Exception:  # missing, or blocked by an OS application-control policy
    HAVE_SKLEARN = False
needs_sklearn = pytest.mark.skipif(not HAVE_SKLEARN, reason="scikit-learn unavailable: training tests skipped")

from datetime import date  # noqa: E402

from eval.generate_claims import _estimate_text  # noqa: E402
from eval.run_eval import evaluate  # noqa: E402
from eval.vehide_claims import generate  # noqa: E402
from vericlaim.pipeline import process_claim  # noqa: E402
from vericlaim.vision.backends import ModelVision, OracleVision  # noqa: E402
from vericlaim.vision.phash import PhotoRegistry, dhash  # noqa: E402
from vericlaim.vision.synth import make_mini_vehide  # noqa: E402
from vericlaim.vision.via import fit_bins, load_via, polygon_area  # noqa: E402


@pytest.fixture(scope="module")
def mini(tmp_path_factory):
    root = tmp_path_factory.mktemp("vehide")
    make_mini_vehide(root, n_train=150, n_val=80)
    return root


def test_polygon_area_and_via_parser(mini, tmp_path):
    assert polygon_area([0, 4, 4, 0], [0, 0, 3, 3]) == 12
    annos = load_via(mini / "0Train_via_annos.json")
    assert len(annos) == 150 and all(0 <= a.damage_fraction <= 1 for a in annos)
    # tolerant to the list form of "regions" and to rect shapes
    alt = {"a.jpg1": {"filename": "a.jpg", "regions": [
        {"shape_attributes": {"name": "rect", "x": 0, "y": 0, "width": 10, "height": 10}, "region_attributes": {"name": "dent"}}]},
        "b.jpg2": {"filename": "b.jpg", "regions": []}}
    p = tmp_path / "alt.json"
    p.write_text(json.dumps(alt), encoding="utf-8")
    out = {a.filename: a for a in load_via(p)}
    assert out["a.jpg"].regions[0].area_px == 100 and out["b.jpg"].regions == []


def test_severity_bins_are_ordered():
    b = fit_bins([i / 100 for i in range(1, 100)])
    assert b.label(0.001) == "minor" and b.label(0.95) == "severe" and b.q1 < b.q2


def test_dhash_detects_same_photo(mini):
    imgs = sorted((mini / "image").glob("*"))[:3]
    h0, h1 = dhash(imgs[0]), dhash(imgs[1])
    assert dhash(imgs[0]) == h0 and h0 != h1
    reg = PhotoRegistry()
    assert reg.check_and_add(h0, "A") == []
    assert reg.check_and_add(h0, "A") == []  # same claim: not a reuse
    assert reg.check_and_add(h0, "B") == ["A"]


@needs_sklearn
def test_train_then_vehide_pipeline(mini, tmp_path, monkeypatch):
    from vericlaim.vision import train as train_cli
    model_path, metrics = tmp_path / "v.json", tmp_path / "m.json"
    monkeypatch.setattr(sys, "argv", ["train", "--vehide", str(mini), "--n-train", "150", "--n-val", "80",
                                      "--out", str(model_path), "--metrics-out", str(metrics)])
    assert train_cli.main() == 0
    m = json.loads(metrics.read_text(encoding="utf-8"))
    assert m["severity_accuracy"] > m["majority_baseline_accuracy"]  # the model beats guessing the majority class

    out = generate(mini, tmp_path / "veh", n_each=8, seed=1)
    claims = json.loads((out / "claims.json").read_text(encoding="utf-8"))
    assert len(claims) == 8 * 6 and not list((out).rglob("*.jpg"))  # text files only, no images copied

    from eval import run_eval
    monkeypatch.setattr(run_eval, "make_vision", lambda kind, ds: None if kind == "none" else (
        OracleVision(json.loads((ds / "vehide-gt.json").read_text(encoding="utf-8"))["images"]) if kind == "oracle"
        else ModelVision(model_path)))
    res = {k: evaluate("vehide", dataset=out, vision=k) for k in ("oracle", "model", "none")}
    assert res["oracle"]["exact_match_pct"] >= 90.0           # perfect vision: pipeline behaves as designed
    assert res["oracle"]["citations_valid_pct"] == 100.0
    assert res["none"]["wrong_automatic_decisions"] == 0      # blind system never auto-decides: it escalates
    assert res["none"]["exact_match_pct"] < res["oracle"]["exact_match_pct"]


def test_photo_reuse_flags_second_claim(env, tmp_path):
    from PIL import Image
    img = tmp_path / "photo.png"
    Image.effect_noise((160, 120), 60).convert("RGB").save(img)
    est = tmp_path / "est.txt"
    est.write_text(_estimate_text(1200.0, date(2026, 7, 12), "VEH-1"), encoding="utf-8")
    base = copy.deepcopy(env["claims"]["CLM-SYN-001"])
    base["attachments"] = [str(img), str(est)]
    base["estimated_amount_eur"] = 1200.0
    base["incident"]["date"] = "2026-07-10"

    class Fixed:
        name = "fixed"

        def predict(self, path):
            from vericlaim.vision.backends import VisionResult
            return VisionResult("moderate", 5.0, 0.9, ["dent"], "fixed")

    reg = PhotoRegistry()
    first = copy.deepcopy(base); first["claim_id"] = "CLM-A"
    second = copy.deepcopy(base); second["claim_id"] = "CLM-B"
    d1, _ = process_claim(first, env["policies"], env["clauses"], tmp_path, vision=Fixed(), registry=reg)
    d2, s2 = process_claim(second, env["policies"], env["clauses"], tmp_path, vision=Fixed(), registry=reg)
    assert d1.route != "fraud_review"
    assert d2.route == "fraud_review" and "PHOTO_REUSE" in {i.code for i in s2.consistency.details}


def test_amount_vs_severity_and_year_typo(env, tmp_path):
    from PIL import Image
    from vericlaim.vision.backends import VisionResult
    img = tmp_path / "p.png"
    Image.effect_noise((160, 120), 40).convert("RGB").save(img)

    class V:
        name = "v"
        sev = "minor"

        def predict(self, path):
            return VisionResult(self.sev, 0.5, 0.95, ["scratch"], "v")

    def run(amount, est_date, cid):
        est = tmp_path / f"{cid}.txt"
        est.write_text(_estimate_text(float(amount), date.fromisoformat(est_date), "V"), encoding="utf-8")
        c = copy.deepcopy(env["claims"]["CLM-SYN-001"])
        c.update(claim_id=cid, estimated_amount_eur=float(amount), attachments=[str(img), str(est)])
        c["incident"]["date"] = "2026-07-10"
        return process_claim(c, env["policies"], env["clauses"], tmp_path, vision=V(), registry=PhotoRegistry())

    d, s = run(15000, "2026-07-12", "CLM-X1")
    assert "AMOUNT_VS_SEVERITY" in {i.code for i in s.consistency.details} and d.route == "fraud_review"
    d, s = run(1500, "2025-07-12", "CLM-X2")
    codes = {i.code for i in s.consistency.details}
    assert "DATE_YEAR_TYPO" in codes and "DATE_ORDER" not in codes and d.route == "human_review"
    d, s = run(1500, "2026-07-12", "CLM-X3")
    assert d.decision == "covered" and d.route == "automatic"


def test_without_vision_raster_photo_goes_to_human_review(env, tmp_path):
    from PIL import Image
    img = tmp_path / "p.png"
    Image.effect_noise((64, 64), 40).convert("RGB").save(img)
    c = copy.deepcopy(env["claims"]["CLM-SYN-001"])
    c["attachments"] = [str(img)]
    d, _ = process_claim(c, env["policies"], env["clauses"], tmp_path)
    assert d.route != "automatic"


def test_portable_model_needs_numpy_only(tmp_path):
    """A saved model loads and predicts without scikit-learn (inference must work on locked-down PCs)."""
    import numpy as np
    from vericlaim.vision.model import LinearHead, VisionModel
    from vericlaim.vision.via import SeverityBins
    d = 5
    head = lambda k: LinearHead(np.zeros(d), np.ones(d), np.eye(k, d), np.zeros(k))
    m = VisionModel("color-texture-v1", SeverityBins(0.02, 0.08), ["minor", "moderate", "severe"], head(3), head(1),
                    ["dent", "scratch"], head(2))
    m.save(tmp_path / "m.json")
    out = VisionModel.load(tmp_path / "m.json").predict_features(np.array([[0.0, 0.0, 9.0, 0.0, 0.0]]))
    assert out["severity"] == ["severe"] and 0.34 < out["confidence"][0] <= 1 and out["type_proba"].shape == (1, 2)


def test_missing_torch_degrades_to_human_review(monkeypatch):
    """Without torch the app must still start: the default vision is None and photos go to human review."""
    import sys
    from vericlaim.vision import backends
    monkeypatch.setitem(sys.modules, "torch", None)
    monkeypatch.setattr(backends, "DEFAULT_MODEL", backends.ROOT / "models" / "vision.json")
    assert backends.load_default_vision() is None
