# Evaluation - split `vehide-model` (120 dossiers)

| Metrique | Valeur |
|---|---|
| Exactitude decision | 85.8 % |
| Exactitude routage | 82.5 % |
| Decision + routage corrects | 82.5 % |
| Niveau de fraude correct | 76.7 % |
| Taux de revue humaine (predit / attendu) | 80.8 % / 66.7 % |
| Precision des decisions automatiques | 100.0 % (0 erreurs) |
| Fraude (triage) precision / rappel / F1 | 0.862 / 0.933 / 0.896 |
| Citations requises presentes | 82.5 % |
| Citations valides | 100.0 % |
| Latence moyenne / p95 / max | 174.41 / 264.31 / 352.48 ms |
| Cout par dossier (manuel -> VeriClaim) | 12.5 EUR -> 4.042 EUR (67.7 %, hypotheses) |

## Matrice de confusion du routage (lignes = attendu)

| attendu \ predit | automatic | human_review | fraud_review |
|---|---|---|---|
| automatic | 23 | 8 | 9 |
| human_review | 0 | 20 | 0 |
| fraud_review | 0 | 4 | 56 |

Fraude : TP=56 FP=9 FN=4 TN=51

## Exactitude par scenario

- clean_covered : 57.5 %
- inflated_vs_photo : 80.0 %
- photo_reuse : 100.0 %
- missing_estimate : 100.0 %
- amount_mismatch : 100.0 %

Par difficulte : {'vehide': 82.5}

## Erreurs (faux positifs / faux negatifs / autres)

- CLM-VEH-029 [inflated_vs_photo] attendu undetermined/fraud_review, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-113 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-018 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-010 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-085 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-099 [clean_covered] attendu covered/automatic, obtenu undetermined/fraud_review (score 0.4)
- CLM-VEH-087 [clean_covered] attendu covered/automatic, obtenu undetermined/fraud_review (score 0.4)
- CLM-VEH-038 [inflated_vs_photo] attendu undetermined/fraud_review, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-119 [clean_covered] attendu covered/automatic, obtenu undetermined/fraud_review (score 0.4)
- CLM-VEH-006 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-027 [inflated_vs_photo] attendu undetermined/fraud_review, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-007 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-105 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-109 [clean_covered] attendu covered/automatic, obtenu undetermined/fraud_review (score 0.4)
- CLM-VEH-017 [clean_covered] attendu covered/automatic, obtenu undetermined/fraud_review (score 0.4)
- CLM-VEH-012 [clean_covered] attendu covered/automatic, obtenu undetermined/fraud_review (score 0.4)
- CLM-VEH-015 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-095 [clean_covered] attendu covered/automatic, obtenu undetermined/fraud_review (score 0.4)
- CLM-VEH-040 [inflated_vs_photo] attendu undetermined/fraud_review, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-001 [clean_covered] attendu covered/automatic, obtenu undetermined/fraud_review (score 0.4)
- CLM-VEH-091 [clean_covered] attendu covered/automatic, obtenu undetermined/fraud_review (score 0.4)
