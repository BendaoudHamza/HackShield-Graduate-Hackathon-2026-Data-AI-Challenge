"""VeriClaim fraud models as Orange learners (used by orange_compare.py and pasted into the
Python Script widgets of vericlaim_model_comparison.ows)."""
import numpy as np
from Orange.classification import Learner, Model

FEATURES = ["n_contradiction_high", "n_contradiction_medium", "n_contradiction_low", "amount_mismatch",
            "date_anomaly", "zone_mismatch", "vehicle_mismatch", "document_rejected", "severity_mismatch",
            "narrative_cue", "n_quality_issues"]
RULE_W = {"date_anomaly": 0.45, "vehicle_mismatch": 0.40, "document_rejected": 0.15, "severity_mismatch": 0.20,
          "narrative_cue": 0.05, "zone_mismatch": 0.20}


def _fraud_index(domain):
    vals = list(domain.class_var.values)
    return vals.index("fraud") if "fraud" in vals else 1


def rule_scores(X, domain):
    i = {a.name: k for k, a in enumerate(domain.attributes)}
    out = []
    for r in X:
        keep = 1.0
        if r[i["amount_mismatch"]]:
            other = r[i["date_anomaly"]] + r[i["vehicle_mismatch"]] + r[i["document_rejected"]]
            keep *= 1 - (0.45 if r[i["n_contradiction_high"]] > other else 0.20)
        for f, w in RULE_W.items():
            keep *= (1 - w) ** int(r[i[f]])
        out.append(1 - keep)
    return np.asarray(out)


class _ProbModel(Model):
    def __init__(self, domain, fn):
        super().__init__(domain)
        self.fn = fn

    def predict(self, X):
        p = np.clip(self.fn(X), 0, 1)
        k = _fraud_index(self.domain)
        P = np.zeros((len(X), 2))
        P[:, k], P[:, 1 - k] = p, 1 - p
        return P.argmax(axis=1), P


class VeriClaimRulesLearner(Learner):
    """Noisy-OR of vericlaim/fraud.py - needs no training data."""
    name = "VeriClaim rules (noisy-OR)"

    def fit_storage(self, data):
        return _ProbModel(data.domain, lambda X: rule_scores(X, data.domain))


def _tabpfn():
    try:
        from tabpfn import TabPFNClassifier
        import os
        kw = {"device": "cpu", "n_estimators": 4, "ignore_pretraining_limits": True}
        ck = os.environ.get("VERICLAIM_TABPFN_CKPT")
        if ck and os.path.exists(ck):
            kw["model_path"] = ck
        return TabPFNClassifier(**kw), "TabPFN v2"
    except Exception:  # Orange's Python may not have tabpfn: same role, sklearn fallback
        from sklearn.ensemble import HistGradientBoostingClassifier
        return HistGradientBoostingClassifier(random_state=0), "HistGB (TabPFN absent)"


def _has_tabpfn():
    try:
        import tabpfn  # noqa: F401
        return True
    except Exception:
        return False


class VeriClaimTabPFNLearner(Learner):
    name = "TabPFN v2 (VeriClaim)"

    def __init__(self, preprocessors=None):
        super().__init__(preprocessors=preprocessors)
        if not _has_tabpfn():
            self.name = "VeriClaim ML (HistGB, TabPFN absent)"

    def fit_storage(self, data):
        m, self.backend = _tabpfn()
        y = (data.Y == _fraud_index(data.domain)).astype(int)
        m.fit(data.X, y)
        return _ProbModel(data.domain, lambda X: m.predict_proba(X)[:, 1])


class VeriClaimHybridLearner(Learner):
    """Deployed score: rules, plus 0.30 x P(TabPFN) when P >= 0.5 and a rule signal exists."""
    name = "VeriClaim hybrid (deployed)"

    def __init__(self, preprocessors=None):
        super().__init__(preprocessors=preprocessors)
        if not _has_tabpfn():
            self.name = "VeriClaim hybrid (HistGB, TabPFN absent)"

    def fit_storage(self, data):
        m, _ = _tabpfn()
        y = (data.Y == _fraud_index(data.domain)).astype(int)
        m.fit(data.X, y)

        def fn(X):
            r = rule_scores(X, data.domain)
            p = m.predict_proba(X)[:, 1]
            add = np.where((p >= 0.5) & (r > 0), 0.30 * p, 0.0)
            return 1 - (1 - r) * (1 - add)
        return _ProbModel(data.domain, fn)
