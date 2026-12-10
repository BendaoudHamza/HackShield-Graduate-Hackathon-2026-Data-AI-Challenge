# Table d'entrainement du modele de fraude (TabPFN)

`synthetic_fraud_cases.csv` : 600 dossiers **synthetiques** (pas de donnees AXA reelles), generes par
`eval/build_fraud_training.py` a partir d'un modele generatif documente dans `vericlaim/fraud_ml.py`
(taux de chaque signal pour un dossier frauduleux vs legitime, 25 % de fraudes, 5 % de bruit d'etiquette).

Colonnes : les 11 signaux calcules par VeriClaim + `is_fraud`. Pour utiliser de vraies etiquettes,
remplacez ce fichier par un CSV aux memes colonnes : TabPFN est re-ajuste au prochain demarrage.
Une absence de piece n'est jamais une colonne (clause C-03 : manque de preuve != fraude).
