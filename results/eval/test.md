# Evaluation - split `test` (85 dossiers)

| Metrique | Valeur |
|---|---|
| Exactitude decision | 94.1 % |
| Exactitude routage | 88.2 % |
| Decision + routage corrects | 88.2 % |
| Niveau de fraude correct | 82.4 % |
| Taux de revue humaine (predit / attendu) | 64.7 % / 70.6 % |
| Precision des decisions automatiques | 83.3 % (5 erreurs) |
| Fraude (triage) precision / rappel / F1 | 0.8 / 0.8 / 0.8 |
| Citations requises presentes | 88.2 % |
| Citations valides | 100.0 % |
| Latence moyenne / p95 / max | 4.82 / 10.29 / 16.9 ms |
| Cout par dossier (manuel -> VeriClaim) | 12.5 EUR -> 3.235 EUR (74.1 %, hypotheses) |

## Matrice de confusion du routage (lignes = attendu)

| attendu \ predit | automatic | human_review | fraud_review |
|---|---|---|---|
| automatic | 25 | 0 | 0 |
| human_review | 0 | 30 | 5 |
| fraud_review | 5 | 0 | 20 |

Fraude : TP=20 FP=5 FN=5 TN=55

## Exactitude par scenario

- estimate_year_typo : 0.0 %
- inflated_consistent : 0.0 %
- missing_estimate : 100.0 %
- date_before_incident : 100.0 %
- amount_within_tolerance : 100.0 %
- out_of_period : 100.0 %
- mechanical_failure : 100.0 %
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

Par difficulte : {'easy': 100.0, 'hard': 60.0}

## Erreurs (faux positifs / faux negatifs / autres)

- CLM-GEN-085 [estimate_year_typo] attendu undetermined/human_review, obtenu undetermined/fraud_review (score 0.4)
- CLM-GEN-072 [inflated_consistent] attendu undetermined/fraud_review, obtenu covered/automatic (score 0.05)
- CLM-GEN-081 [estimate_year_typo] attendu undetermined/human_review, obtenu undetermined/fraud_review (score 0.4)
- CLM-GEN-082 [estimate_year_typo] attendu undetermined/human_review, obtenu undetermined/fraud_review (score 0.4)
- CLM-GEN-084 [estimate_year_typo] attendu undetermined/human_review, obtenu undetermined/fraud_review (score 0.4)
- CLM-GEN-083 [estimate_year_typo] attendu undetermined/human_review, obtenu undetermined/fraud_review (score 0.4)
- CLM-GEN-074 [inflated_consistent] attendu undetermined/fraud_review, obtenu covered/automatic (score 0.05)
- CLM-GEN-073 [inflated_consistent] attendu undetermined/fraud_review, obtenu covered/automatic (score 0.05)
- CLM-GEN-075 [inflated_consistent] attendu undetermined/fraud_review, obtenu covered/automatic (score 0.05)
- CLM-GEN-071 [inflated_consistent] attendu undetermined/fraud_review, obtenu covered/automatic (score 0.05)
