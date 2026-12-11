# Evaluation - split `vehide-oracle` (120 dossiers)

| Metrique | Valeur |
|---|---|
| Exactitude decision | 100.0 % |
| Exactitude routage | 100.0 % |
| Decision + routage corrects | 100.0 % |
| Niveau de fraude correct | 100.0 % |
| Taux de revue humaine (predit / attendu) | 66.7 % / 66.7 % |
| Precision des decisions automatiques | 100.0 % (0 erreurs) |
| Fraude (triage) precision / rappel / F1 | 1.0 / 1.0 / 1.0 |
| Citations requises presentes | 100.0 % |
| Citations valides | 100.0 % |
| Latence moyenne / p95 / max | 10.07 / 17.29 / 28.98 ms |
| Cout par dossier (manuel -> VeriClaim) | 12.5 EUR -> 3.333 EUR (73.3 %, hypotheses) |

## Matrice de confusion du routage (lignes = attendu)

| attendu \ predit | automatic | human_review | fraud_review |
|---|---|---|---|
| automatic | 40 | 0 | 0 |
| human_review | 0 | 20 | 0 |
| fraud_review | 0 | 0 | 60 |

Fraude : TP=60 FP=0 FN=0 TN=60

## Exactitude par scenario

- inflated_vs_photo : 100.0 %
- clean_covered : 100.0 %
- photo_reuse : 100.0 %
- missing_estimate : 100.0 %
- amount_mismatch : 100.0 %

Par difficulte : {'vehide': 100.0}

## Erreurs (faux positifs / faux negatifs / autres)

- aucune
