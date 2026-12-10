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

## Réseau de neurones (MLP)

Le workflow contient aussi un widget **Neural Network** (MLP à deux couches cachées 32 puis 16 neurones, ReLU, Adam,
pénalité L2 0,001, 1 000 itérations au maximum), relié aux deux Test and Score. Le même modèle est dans
`compare_models.py` (avec standardisation des entrées et arrêt anticipé) et dans `orange_compare.py`.
Résultats : `out/metrics_mlp.csv`.

| Protocole | AUC MLP | Pour comparaison |
|---|---|---|
| Test sur 2 000 dossiers, scikit-learn | 0,818 | régression logistique 0,872, règles 0,863 |
| Test sur 2 000 dossiers, Orange | 0,828 | hybride 0,868, Naive Bayes 0,878 |
| Validation croisée 10x5, scikit-learn | 0,866 ± 0,035 | |
| Validation croisée 10 plis, Orange | 0,798 | hybride 0,877 |
| 20 dossiers étiquetés | 0,68 | TabPFN 0,79, règles 0,863 (sans étiquette) |

Le MLP est le moins bon des modèles testés sur ces données. Ce n'est pas une surprise : les 11 variables sont des
compteurs et des indicateurs 0/1, presque additifs, et 600 exemples ne suffisent pas à un réseau de neurones pour faire
mieux qu'une régression logistique. Nous le gardons dans la comparaison pour le montrer, pas dans l'application.
