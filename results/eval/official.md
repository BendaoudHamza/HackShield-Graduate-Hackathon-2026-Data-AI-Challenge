# Evaluation - split `official` (4 dossiers)

| Metrique | Valeur |
|---|---|
| Exactitude decision | 100.0 % |
| Exactitude routage | 100.0 % |
| Decision + routage corrects | 100.0 % |
| Niveau de fraude correct | 100.0 % |
| Taux de revue humaine (predit / attendu) | 50.0 % / 50.0 % |
| Precision des decisions automatiques | 100.0 % (0 erreurs) |
| Fraude (triage) precision / rappel / F1 | 1.0 / 1.0 / 1.0 |
| Citations requises presentes | 100.0 % |
| Citations valides | 100.0 % |
| Latence moyenne / p95 / max | 5.34 / 11.85 / 11.85 ms |
| Cout par dossier (manuel -> VeriClaim) | 12.5 EUR -> 2.5 EUR (80.0 %, hypotheses) |

## Matrice de confusion du routage (lignes = attendu)

| attendu \ predit | automatic | human_review | fraud_review |
|---|---|---|---|
| automatic | 2 | 0 | 0 |
| human_review | 0 | 1 | 0 |
| fraud_review | 0 | 0 | 1 |

Fraude : TP=1 FP=0 FN=0 TN=3

## Exactitude par scenario

- official : 100.0 %

Par difficulte : {'official': 100.0}

## Erreurs (faux positifs / faux negatifs / autres)

- aucune
