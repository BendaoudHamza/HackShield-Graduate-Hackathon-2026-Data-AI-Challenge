# Comparaison du modele de fraude (Python + Orange)

```powershell
pip install matplotlib reportlab            # + requirements.txt du projet
python eval/model_comparison/compare_models.py          # metriques, ROC, PR, confusions, courbe d'apprentissage
python eval/model_comparison/compare_models.py --kaggle fraud_oracle.csv   # + jeu Kaggle (a telecharger sur kaggle.com)
pip install orange3
python eval/model_comparison/orange_compare.py          # memes chiffres calcules par Orange.evaluation
python eval/model_comparison/make_report.py             # out/VeriClaim_comparaison_modeles.pdf
```

## Ouvrir le workflow Orange

1. `pip install orange3` puis `python -m Orange.canvas` (ou Orange installe depuis orangedatamining.com).
2. File > Open : `eval/model_comparison/vericlaim_model_comparison.ows` (garder le dossier `out/` a cote : les fichiers
   `vericlaim_fraud_train.tab` / `_test.tab` sont charges par chemin relatif).
3. Dans les 3 widgets **Python Script** (nos modeles), cliquer **Run** une fois.
4. Ouvrir **Test and Score**, choisir la cible `fraud` ; puis **ROC Analysis** et **Confusion Matrix**.

TabPFN dans Orange : `pip install tabpfn` dans le Python d'Orange (sinon le widget utilise un gradient boosting et le dit
dans son nom). Pour utiliser le checkpoint local : variable `VERICLAIM_TABPFN_CKPT=...\models\tabpfn\tabpfn-v2-classifier.ckpt`.
