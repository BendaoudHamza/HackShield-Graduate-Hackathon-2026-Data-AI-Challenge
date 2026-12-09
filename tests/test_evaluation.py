"""Tests du module d'evaluation (metriques, intervalles, reproductibilite)."""

import json

from vericlaim.evaluation import code_fingerprint, official_cases, wilson
from tests.conftest import ROOT


def test_wilson_handles_zero_errors():
    lo, hi = wilson(12, 12)
    assert hi == 1.0 and 0.70 < lo < 0.80  # jamais [1, 1] : l'incertitude reste visible


def test_wilson_empty():
    assert wilson(0, 0) is None


def test_official_cases_all_conform():
    assert all(c["all_ok"] for c in official_cases())


def test_generator_labels_cover_all_scenarios():
    for split in ("dev", "test", "test-v2"):
        labels = json.loads((ROOT / "data" / "eval" / split / "labels.json").read_text("utf-8"))
        assert len({l["scenario"] for l in labels}) == 17
        assert len({l["claim_id"] for l in labels}) == len(labels)


def test_dev_and_test_vocabulary_are_disjoint():
    import importlib.util

    spec = importlib.util.spec_from_file_location("gen", ROOT / "scripts" / "generate_eval_set.py")
    gen = importlib.util.module_from_spec(spec)
    import sys

    sys.modules["gen"] = gen  # requis par @dataclass
    spec.loader.exec_module(gen)
    for pool in (gen.COLLISION_DESC, gen.IMG_DAMAGED, gen.IMG_CLEAN, gen.AMOUNT_LINES, gen.DATE_LINES, gen.ZONE_LINES):
        assert not set(gen.half(pool, "dev")) & set(gen.half(pool, "test"))


def test_fingerprint_is_stable():
    assert code_fingerprint() == code_fingerprint()


def test_test_v2_vocabulary_is_new():
    """test-v2 : aucune formulation commune avec dev ni test."""
    import importlib.util
    import sys

    spec = importlib.util.spec_from_file_location("gen2", ROOT / "scripts" / "generate_eval_set.py")
    gen = importlib.util.module_from_spec(spec)
    sys.modules["gen2"] = gen
    spec.loader.exec_module(gen)
    for name, v2_pool in gen.V2.items():
        if name == "ZONES":
            for key, pool in v2_pool.items():
                assert not set(pool) & set(gen.ZONES[key]), key
        else:
            assert not set(v2_pool) & set(getattr(gen, name)), name
