"""Same comparison with the Orange Data Mining library (pip install orange3).

    python eval/model_comparison/orange_compare.py
Writes out/*.tab (Orange format, class = is_fraud) and out/orange_metrics.csv
(Test on test data + 10-fold CV, computed by Orange.evaluation)."""
import csv
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.environ.setdefault("VERICLAIM_TABPFN_CKPT", str(HERE.parents[1] / "models" / "tabpfn" / "tabpfn-v2-classifier.ckpt"))

import Orange  # noqa: E402
from Orange.evaluation import CA, AUC, F1, CrossValidation, Precision, Recall, TestOnTestData  # noqa: E402

from orange_learners import FEATURES, VeriClaimHybridLearner, VeriClaimRulesLearner, VeriClaimTabPFNLearner  # noqa: E402

OUT = HERE / "out"


def to_tab(csv_path: Path) -> Path:
    rows = list(csv.reader(csv_path.open(encoding="utf-8")))
    tab = csv_path.with_suffix(".tab")
    with tab.open("w", encoding="utf-8") as fh:
        fh.write("\t".join(rows[0]) + "\n")
        fh.write("\t".join(["continuous"] * len(FEATURES) + ["fraud legit"]) + "\n")
        fh.write("\t".join([""] * len(FEATURES) + ["class"]) + "\n")
        for r in rows[1:]:
            fh.write("\t".join(r) + "\n")
    return tab


def learners():
    from Orange.classification import (GBClassifier, KNNLearner, LogisticRegressionLearner, NaiveBayesLearner,
                                       NNClassificationLearner, RandomForestLearner, SVMLearner, TreeLearner)
    L = [VeriClaimRulesLearner(), VeriClaimTabPFNLearner(), VeriClaimHybridLearner(),
         LogisticRegressionLearner(), RandomForestLearner(n_estimators=300, random_state=0), GBClassifier(random_state=0),
         KNNLearner(n_neighbors=15), NaiveBayesLearner(), SVMLearner(probability=True), TreeLearner(max_depth=5),
         # Same MLP as the "Neural Network" widget of the .ows (32-16 ReLU, Adam, 1000 iterations max).
         NNClassificationLearner(hidden_layer_sizes=(32, 16), activation="relu", solver="adam", alpha=1e-3,
                                 max_iter=1000, random_state=0)]
    names = ["VeriClaim rules (noisy-OR)", "TabPFN v2 (VeriClaim)", "VeriClaim hybrid (deployed)", "Logistic Regression",
             "Random Forest", "Gradient Boosting", "kNN (k=15)", "Naive Bayes", "SVM", "Tree", "Neural Network (MLP)"]
    return L, names


def scores(res, names):
    fraud = list(res.domain.class_var.values).index("fraud")
    out = {}
    m = {"AUC": AUC(res, target=fraud), "CA": CA(res), "Precision": Precision(res, target=fraud),
         "Recall": Recall(res, target=fraud), "F1": F1(res, target=fraud)}
    for k, n in enumerate(names):
        out[n] = {key: float(v[k]) for key, v in m.items()}
    return out


if __name__ == "__main__":
    train = Orange.data.Table(str(to_tab(OUT / "vericlaim_fraud_train.csv")))
    test = Orange.data.Table(str(to_tab(OUT / "vericlaim_fraud_test.csv")))
    L, names = learners()
    t = scores(TestOnTestData()(train, test, L), names)
    cv = scores(CrossValidation(k=10, random_state=0, stratified=True)(train, L), names)
    with (OUT / "orange_metrics.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["model", "test AUC", "test CA", "test Precision", "test Recall", "test F1", "CV10 AUC", "CV10 F1"])
        for n in sorted(names, key=lambda n: -t[n]["AUC"]):
            w.writerow([n] + [f"{t[n][k]:.3f}" for k in ("AUC", "CA", "Precision", "Recall", "F1")]
                       + [f"{cv[n]['AUC']:.3f}", f"{cv[n]['F1']:.3f}"])
            print(f"{n:32s} test AUC {t[n]['AUC']:.3f} F1 {t[n]['F1']:.3f} | CV10 AUC {cv[n]['AUC']:.3f} F1 {cv[n]['F1']:.3f}")
