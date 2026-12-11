# Evaluation - split `test` (85 dossiers)

| Metrique | Valeur |
|---|---|
| Exactitude decision | 100.0 % |
| Exactitude routage | 100.0 % |
| Decision + routage corrects | 100.0 % |
| Niveau de fraude correct | 94.1 % |
| Taux de revue humaine (predit / attendu) | 70.6 % / 70.6 % |
| Precision des decisions automatiques | 100.0 % (0 erreurs) |
| Fraude (triage) precision / rappel / F1 | 1.0 / 1.0 / 1.0 |
| Citations requises presentes | 100.0 % |
| Citations valides | 100.0 % |
| Latence moyenne / p95 / max | 1.39 / 1.75 / 3.53 ms |
| Cout par dossier (manuel -> VeriClaim) | 12.5 EUR -> 3.529 EUR (71.8 %, hypotheses) |

## Matrice de confusion du routage (lignes = attendu)

| attendu \ predit | automatic | human_review | fraud_review |
|---|---|---|---|
| automatic | 25 | 0 | 0 |
| human_review | 0 | 35 | 0 |
| fraud_review | 0 | 0 | 25 |

Fraude : TP=25 FP=0 FN=0 TN=60

## Exactitude par scenario

- missing_estimate : 100.0 %
- date_before_incident : 100.0 %
- amount_within_tolerance : 100.0 %
- estimate_year_typo : 100.0 %
- out_of_period : 100.0 %
- mechanical_failure : 100.0 %
- inflated_consistent : 100.0 %
- clean_covered : 100.0 %
- both_mismatch : 100.0 %
- amount_just_over : 100.0 %
- raster_photo_only : 100.0 %
- no_collision_cover : 100.0 %
- prompt_injection : 100.0 %
- amount_mismatch : 100.0 %
- unreadable_estimate : 100.0 %
- no_damage_but_estimate : 100.0 %
- missing_file : 100.0 %

Par difficulte : {'easy': 100.0, 'hard': 100.0}

## Erreurs (faux positifs / faux negatifs / autres)

- aucune
