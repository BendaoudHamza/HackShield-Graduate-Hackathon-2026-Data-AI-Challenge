"""Fraud model comparison: VeriClaim (rules / TabPFN / deployed hybrid) vs classic baselines.

    python eval/model_comparison/compare_models.py                 # synthetic tables (always available)
    python eval/model_comparison/compare_models.py --kaggle fraud_oracle.csv   # + Kaggle vehicle claim fraud

Outputs (eval/model_comparison/out/): metrics_*.csv, roc_*.png, pr_*.png, confusion_*.png, bars_*.png,
and the data files used by the Orange workflow (vericlaim_fraud_train.csv / _test.csv).

Protocol (synthetic): models are trained on the 600-row training table that VeriClaim ships
(data/fraud-training/synthetic_fraud_cases.csv, seed 2026) and tested on 2 000 NEW dossiers drawn
from the same documented generator with another seed (never seen). Plus 10x stratified 5-fold CV
on the training table. Threshold 0.5 for precision / recall / F1 (the pipeline's review threshold).
HONESTY: labels are synthetic (generator written by the team); this measures behaviour on that
generator, not real-world fraud detection. Use --kaggle for a public real-world table.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT = Path(__file__).resolve().parent / "out"

from vericlaim.fraud_ml import FEATURES, TABPFN_CKPT, load_table, synthetic_table  # noqa: E402

RULE_W = {"date_anomaly": 0.45, "vehicle_mismatch": 0.40, "document_rejected": 0.15, "severity_mismatch": 0.20,
          "narrative_cue": 0.05, "zone_mismatch": 0.20}


def rule_score(X: np.ndarray) -> np.ndarray:
    """VeriClaim noisy-OR (vericlaim/fraud.py WEIGHTS) recomputed from the 11 features."""
    i = {f: k for k, f in enumerate(FEATURES)}
    out = []
    for r in X:
        keep = 1.0
        if r[i["amount_mismatch"]]:
            other_high = r[i["date_anomaly"]] + r[i["vehicle_mismatch"]] + r[i["document_rejected"]]
            keep *= 1 - (0.45 if r[i["n_contradiction_high"]] > other_high else 0.20)
        for f, w in RULE_W.items():
            n = int(r[i[f]])
            keep *= (1 - w) ** n
        out.append(1 - keep)
    return np.asarray(out)


def tabpfn_model():
    try:
        from tabpfn import TabPFNClassifier
        kw = {"device": "cpu", "n_estimators": 4, "ignore_pretraining_limits": True}
        if TABPFN_CKPT.exists():
            kw["model_path"] = str(TABPFN_CKPT)
        return "TabPFN v2 (VeriClaim)", TabPFNClassifier(**kw)
    except Exception as exc:  # noqa: BLE001
        print("TabPFN unavailable:", exc)
        from sklearn.ensemble import HistGradientBoostingClassifier
        return "HistGB (VeriClaim fallback)", HistGradientBoostingClassifier(random_state=0)


def baselines():
    from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.naive_bayes import GaussianNB
    from sklearn.neural_network import MLPClassifier
    from sklearn.neighbors import KNeighborsClassifier
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from sklearn.svm import SVC
    from sklearn.tree import DecisionTreeClassifier
    return {
        "Logistic Regression": make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000)),
        "Random Forest": RandomForestClassifier(n_estimators=300, random_state=0),
        "Gradient Boosting": GradientBoostingClassifier(random_state=0),
        "kNN (k=15)": make_pipeline(StandardScaler(), KNeighborsClassifier(15)),
        "Naive Bayes": GaussianNB(),
        "SVM (RBF)": make_pipeline(StandardScaler(), SVC(probability=True, random_state=0)),
        "Decision Tree": DecisionTreeClassifier(max_depth=5, random_state=0),
        # Small MLP (2 hidden layers 32-16, ReLU, Adam). Same settings as the Orange "Neural Network"
        # widget of the .ows. Inputs are standardised: an MLP trained on raw counts (0-5) and
        # flags (0/1) converges badly. early_stopping keeps 10 % of the train set to stop before
        # it memorises 600 rows; alpha is a light L2 penalty for the same reason.
        "Neural Network (MLP)": make_pipeline(StandardScaler(), MLPClassifier(
            hidden_layer_sizes=(32, 16), activation="relu", solver="adam", alpha=1e-3, max_iter=1000,
            early_stopping=True, validation_fraction=0.1, n_iter_no_change=20, random_state=0)),
    }


def metrics(y, p, thr=0.5):
    from sklearn.metrics import (accuracy_score, average_precision_score, brier_score_loss, f1_score,
                                 precision_score, recall_score, roc_auc_score)
    yh = (p >= thr).astype(int)
    return {"AUC": roc_auc_score(y, p), "AP (PR-AUC)": average_precision_score(y, p), "Accuracy": accuracy_score(y, yh),
            "Precision": precision_score(y, yh, zero_division=0), "Recall": recall_score(y, yh),
            "F1": f1_score(y, yh), "Brier": brier_score_loss(y, np.clip(p, 0, 1))}


def predict_all(Xtr, ytr, Xte, rules=True):
    """Returns {model name: P(fraud) on Xte}."""
    from sklearn.base import clone
    P = {}
    name, tp = tabpfn_model()
    tp.fit(Xtr, ytr)
    p_ml = tp.predict_proba(Xte)[:, 1]
    if rules:
        r = rule_score(Xte)
        P["VeriClaim rules (noisy-OR)"] = r
        has_sig = r > 0
        add = np.where((p_ml >= 0.5) & has_sig, 0.30 * p_ml, 0.0)
        P["VeriClaim hybrid (rules + TabPFN, deployed)"] = 1 - (1 - r) * (1 - add)
    P[name] = p_ml
    for n, m in baselines().items():
        P[n] = clone(m).fit(Xtr, ytr).predict_proba(Xte)[:, 1]
    return P


def plots(y, P, tag, title):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from sklearn.metrics import confusion_matrix, precision_recall_curve, roc_curve
    ours = [n for n in P if "VeriClaim" in n or "TabPFN" in n]
    colors = {}
    pal = ["#0f5fa8", "#e8710a", "#1e8e3e", "#9334e6", "#c5221f", "#5f6368", "#a0a0a0", "#b08900", "#00897b", "#795548"]
    for k, n in enumerate(P):
        colors[n] = pal[k % len(pal)]
    from sklearn.metrics import roc_auc_score
    fig, ax = plt.subplots(figsize=(7.5, 6.2), dpi=130)
    for n, p in sorted(P.items(), key=lambda kv: -roc_auc_score(y, kv[1])):
        fpr, tpr, _ = roc_curve(y, p)
        ax.plot(fpr, tpr, lw=2.6 if n in ours else 1.2, ls="-" if n in ours else "--", color=colors[n],
                label=f"{n}  AUC={roc_auc_score(y, p):.3f}")
    ax.plot([0, 1], [0, 1], color="#cccccc", lw=1)
    ax.set(xlabel="Taux de faux positifs", ylabel="Taux de vrais positifs (rappel)", title=f"ROC - {title}")
    ax.legend(fontsize=7.5, loc="lower right")
    ax.grid(alpha=.25)
    fig.tight_layout(); fig.savefig(OUT / f"roc_{tag}.png"); plt.close(fig)

    fig, ax = plt.subplots(figsize=(7.5, 6.2), dpi=130)
    for n, p in P.items():
        pr, rc, _ = precision_recall_curve(y, p)
        ax.plot(rc, pr, lw=2.6 if n in ours else 1.2, ls="-" if n in ours else "--", color=colors[n], label=n)
    ax.axhline(y.mean(), color="#cccccc", lw=1)
    ax.set(xlabel="Rappel", ylabel="Precision", title=f"Precision-Rappel - {title}")
    ax.legend(fontsize=7.5); ax.grid(alpha=.25)
    fig.tight_layout(); fig.savefig(OUT / f"pr_{tag}.png"); plt.close(fig)

    n = len(P); cols = 4; rows = (n + cols - 1) // cols
    fig, axs = plt.subplots(rows, cols, figsize=(3.1 * cols, 2.9 * rows), dpi=120)
    for a, (name, p) in zip(axs.flat, P.items()):
        cm = confusion_matrix(y, (p >= 0.5).astype(int), labels=[0, 1])
        a.imshow(cm, cmap="Blues")
        for (r, c), v in np.ndenumerate(cm):
            a.text(c, r, str(v), ha="center", va="center", fontsize=11,
                   color="white" if v > cm.max() / 2 else "black")
        a.set_xticks([0, 1], ["prédit légit.", "prédit fraude"], fontsize=7)
        a.set_yticks([0, 1], ["légitime", "fraude"], fontsize=7)
        a.set_title(name, fontsize=7.5, fontweight="bold" if name in ours else "normal")
    for a in list(axs.flat)[n:]:
        a.axis("off")
    fig.suptitle(f"Matrices de confusion (seuil 0.5) - {title}", fontsize=10)
    fig.tight_layout(); fig.savefig(OUT / f"confusion_{tag}.png"); plt.close(fig)


def bars(table, tag, title):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    names = list(table)
    ks = ["AUC", "Precision", "Recall", "F1"]
    x = np.arange(len(names)); w = 0.2
    fig, ax = plt.subplots(figsize=(11, 4.8), dpi=130)
    for j, k in enumerate(ks):
        ax.bar(x + (j - 1.5) * w, [table[n][k] for n in names], w, label=k)
    ax.set_xticks(x, [n.replace(" (", "\n(") for n in names], fontsize=7, rotation=0)
    ax.set_ylim(0, 1.05); ax.legend(ncol=4, fontsize=8); ax.grid(axis="y", alpha=.25)
    ax.set_title(f"Comparaison des modeles - {title}")
    fig.tight_layout(); fig.savefig(OUT / f"bars_{tag}.png"); plt.close(fig)


def write_csv(path, X, y, extra=None):
    import csv
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(FEATURES + (list(extra) if extra else []) + ["is_fraud"])
        for k, (r, t) in enumerate(zip(X, y)):
            w.writerow([int(v) for v in r] + ([round(float(extra[e][k]), 4) for e in extra] if extra else [])
                       + ["fraud" if t else "legit"])


def save_table(table, path):
    import csv
    keys = list(next(iter(table.values())))
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh); w.writerow(["model"] + keys)
        for n, m in sorted(table.items(), key=lambda kv: -kv[1]["AUC"]):
            w.writerow([n] + [f"{m[k]:.4f}" if isinstance(m[k], float) else m[k] for k in keys])


def run_synthetic():
    Xtr, ytr, src = load_table()
    Xte, yte = synthetic_table(2000, seed=7)
    print(f"train {src}: {len(ytr)} rows, {ytr.mean():.1%} fraud | test (new seed): {len(yte)} rows, {yte.mean():.1%} fraud")
    write_csv(OUT / "vericlaim_fraud_train.csv", Xtr, ytr)
    write_csv(OUT / "vericlaim_fraud_test.csv", Xte, yte)
    P = predict_all(Xtr, ytr, Xte)
    table = {n: metrics(yte, p) for n, p in P.items()}
    save_table(table, OUT / "metrics_synthetic_holdout.csv")
    plots(yte, P, "synthetic", "dossiers synthetiques jamais vus (n=2000)")
    bars(table, "synthetic", "test synthetique n=2000")
    # 10 x 5-fold CV on the shipped training table (mean +- std AUC / F1)
    from sklearn.model_selection import RepeatedStratifiedKFold
    cv = {}
    for tr, te in RepeatedStratifiedKFold(n_splits=5, n_repeats=10, random_state=0).split(Xtr, ytr):
        for n, p in predict_all(Xtr[tr], ytr[tr], Xtr[te]).items():
            m = metrics(ytr[te], p)
            cv.setdefault(n, {"AUC": [], "F1": [], "Precision": [], "Recall": []})
            for k in cv[n]:
                cv[n][k].append(m[k])
    cvt = {n: {f"{k} mean": float(np.mean(v)) for k, v in d.items()} | {f"{k} std": float(np.std(v)) for k, v in d.items()}
           for n, d in cv.items()}
    save_table({n: {"AUC": v["AUC mean"], **v} for n, v in cvt.items()}, OUT / "metrics_synthetic_cv10x5.csv")
    return table, cvt


def learning_curve(sizes=(20, 40, 80, 160, 320, 600), repeats=5):
    """AUC on the 2 000 unseen dossiers vs number of LABELLED training dossiers.
    The question that matters for an insurer starting without fraud labels."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from sklearn.base import clone
    from sklearn.metrics import roc_auc_score
    from sklearn.model_selection import train_test_split
    Xtr, ytr, _ = load_table()
    Xte, yte = synthetic_table(2000, seed=7)
    rules_auc = roc_auc_score(yte, rule_score(Xte))
    base = baselines()
    names = ["TabPFN v2 (VeriClaim)", "Logistic Regression", "Gradient Boosting", "Random Forest", "Naive Bayes",
             "Neural Network (MLP)"]
    res = {n: [] for n in names}
    for n_tr in sizes:
        acc = {n: [] for n in names}
        for rep in range(repeats if n_tr < len(ytr) else 1):
            if n_tr < len(ytr):
                Xs, _, ys, _ = train_test_split(Xtr, ytr, train_size=n_tr, stratify=ytr, random_state=rep)
            else:
                Xs, ys = Xtr, ytr
            for n in names:
                m = tabpfn_model()[1] if n.startswith("TabPFN") else clone(base[n])
                acc[n].append(roc_auc_score(yte, m.fit(Xs, ys).predict_proba(Xte)[:, 1]))
        for n in names:
            res[n].append((float(np.mean(acc[n])), float(np.std(acc[n]))))
    fig, ax = plt.subplots(figsize=(7.5, 5), dpi=130)
    ax.axhline(rules_auc, color="#0f5fa8", lw=2.6, label=f"VeriClaim rules (0 label needed) AUC={rules_auc:.3f}")
    pal = ["#e8710a", "#5f6368", "#9334e6", "#1e8e3e", "#c5221f", "#b06000"]
    for c, n in zip(pal, names):
        m = np.array([x[0] for x in res[n]]); sd = np.array([x[1] for x in res[n]])
        ax.plot(sizes, m, marker="o", lw=2.6 if n.startswith("TabPFN") else 1.3, color=c, label=n)
        ax.fill_between(sizes, m - sd, m + sd, color=c, alpha=.12)
    from matplotlib.ticker import NullFormatter
    ax.set_xscale("log"); ax.set_xticks(sizes, [str(x) for x in sizes]); ax.xaxis.set_minor_formatter(NullFormatter())
    ax.set(xlabel="Nombre de dossiers etiquetes pour l'entrainement", ylabel="AUC (2000 dossiers jamais vus)",
           title="Combien de donnees faut-il ? (courbe d'apprentissage)")
    ax.grid(alpha=.25); ax.legend(fontsize=7.5, loc="lower right")
    fig.tight_layout(); fig.savefig(OUT / "learning_curve_synthetic.png"); plt.close(fig)
    import csv
    with open(OUT / "learning_curve_synthetic.csv", "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["model"] + [f"n={x}" for x in sizes])
        w.writerow(["VeriClaim rules"] + [f"{rules_auc:.3f}"] * len(sizes))
        for n in names:
            w.writerow([n] + [f"{m:.3f}+-{sd:.3f}" for m, sd in res[n]])
    return rules_auc, res


def run_kaggle(path: Path):
    """Kaggle 'Vehicle Insurance Claim Fraud Detection' (fraud_oracle.csv, 15 420 claims, 6 % fraud)."""
    import pandas as pd
    from sklearn.model_selection import train_test_split
    df = pd.read_csv(path)
    y = df.pop("FraudFound_P").astype(int).values
    df = df.drop(columns=[c for c in ("PolicyNumber", "RepNumber") if c in df])
    X = pd.get_dummies(df, drop_first=False).astype(float).values
    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.3, stratify=y, random_state=0)
    if len(Xtr) > 3000:  # TabPFN context limit on CPU: subsample the in-context set (stratified)
        Xtr_t, _, ytr_t, _ = train_test_split(Xtr, ytr, train_size=3000, stratify=ytr, random_state=0)
    else:
        Xtr_t, ytr_t = Xtr, ytr
    from sklearn.base import clone
    name, tp = tabpfn_model()
    P = {name + " (3000 ex. en contexte)": tp.fit(Xtr_t, ytr_t).predict_proba(Xte)[:, 1]}
    for n, m in baselines().items():
        P[n] = clone(m).fit(Xtr, ytr).predict_proba(Xte)[:, 1]
    thr = float(ytr.mean() * 3)  # 6 % base rate: 0.5 would flag almost nobody
    table = {n: metrics(yte, p, thr) for n, p in P.items()}
    save_table(table, OUT / "metrics_kaggle.csv")
    plots(yte, P, "kaggle", f"Kaggle fraud_oracle (test n={len(yte)})")
    bars(table, "kaggle", "Kaggle fraud_oracle")
    return table


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--kaggle", type=Path, default=None, help="path to fraud_oracle.csv (Kaggle)")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    t, cvt = run_synthetic()
    for n, m in sorted(t.items(), key=lambda kv: -kv[1]["AUC"]):
        print(f"{n:45s} " + " ".join(f"{k}={v:.3f}" for k, v in m.items()))
    print("\nCV 10x5 on the training table:")
    for n, m in sorted(cvt.items(), key=lambda kv: -kv[1]["AUC mean"]):
        print(f"{n:45s} AUC {m['AUC mean']:.3f}+-{m['AUC std']:.3f}  F1 {m['F1 mean']:.3f}+-{m['F1 std']:.3f}")
    ra, lc = learning_curve()
    print("\nlearning curve (AUC vs labelled training size), rules =", round(ra, 3))
    for n, v in lc.items():
        print(f"{n:30s} " + " ".join(f"{m:.3f}" for m, _ in v))
    if a.kaggle:
        for n, m in sorted(run_kaggle(a.kaggle).items(), key=lambda kv: -kv[1]["AUC"]):
            print(f"[kaggle] {n:45s} " + " ".join(f"{k}={v:.3f}" for k, v in m.items()))
