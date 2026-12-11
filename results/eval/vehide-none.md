# Evaluation - split `vehide-none` (120 dossiers)

| Metrique | Valeur |
|---|---|
| Exactitude decision | 66.7 % |
| Exactitude routage | 50.0 % |
| Decision + routage corrects | 50.0 % |
| Niveau de fraude correct | 50.0 % |
| Taux de revue humaine (predit / attendu) | 100.0 % / 66.7 % |
| Precision des decisions automatiques | None % (0 erreurs) |
| Fraude (triage) precision / rappel / F1 | 1.0 / 0.667 / 0.8 |
| Citations requises presentes | 50.0 % |
| Citations valides | 100.0 % |
| Latence moyenne / p95 / max | 13.34 / 21.91 / 57.74 ms |
| Cout par dossier (manuel -> VeriClaim) | 12.5 EUR -> 5.0 EUR (60.0 %, hypotheses) |

## Matrice de confusion du routage (lignes = attendu)

| attendu \ predit | automatic | human_review | fraud_review |
|---|---|---|---|
| automatic | 0 | 40 | 0 |
| human_review | 0 | 20 | 0 |
| fraud_review | 0 | 20 | 40 |

Fraude : TP=40 FP=0 FN=20 TN=60

## Exactitude par scenario

- inflated_vs_photo : 0.0 %
- clean_covered : 0.0 %
- photo_reuse : 100.0 %
- missing_estimate : 100.0 %
- amount_mismatch : 100.0 %

Par difficulte : {'vehide': 50.0}

## Erreurs (faux positifs / faux negatifs / autres)

- CLM-VEH-029 [inflated_vs_photo] attendu undetermined/fraud_review, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-113 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-019 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-018 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-111 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-022 [inflated_vs_photo] attendu undetermined/fraud_review, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-031 [inflated_vs_photo] attendu undetermined/fraud_review, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-107 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-034 [inflated_vs_photo] attendu undetermined/fraud_review, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-021 [inflated_vs_photo] attendu undetermined/fraud_review, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-008 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-011 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-010 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-004 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-085 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-020 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-089 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-099 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-003 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-117 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-033 [inflated_vs_photo] attendu undetermined/fraud_review, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-087 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-103 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-038 [inflated_vs_photo] attendu undetermined/fraud_review, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-093 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-028 [inflated_vs_photo] attendu undetermined/fraud_review, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-119 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-039 [inflated_vs_photo] attendu undetermined/fraud_review, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-030 [inflated_vs_photo] attendu undetermined/fraud_review, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-024 [inflated_vs_photo] attendu undetermined/fraud_review, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-081 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-006 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-023 [inflated_vs_photo] attendu undetermined/fraud_review, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-013 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-101 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-035 [inflated_vs_photo] attendu undetermined/fraud_review, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-027 [inflated_vs_photo] attendu undetermined/fraud_review, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-037 [inflated_vs_photo] attendu undetermined/fraud_review, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-007 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-105 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-025 [inflated_vs_photo] attendu undetermined/fraud_review, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-083 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-026 [inflated_vs_photo] attendu undetermined/fraud_review, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-014 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-109 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-016 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-017 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-009 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-005 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-036 [inflated_vs_photo] attendu undetermined/fraud_review, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-012 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-015 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-097 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-095 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-115 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-032 [inflated_vs_photo] attendu undetermined/fraud_review, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-040 [inflated_vs_photo] attendu undetermined/fraud_review, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-001 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-002 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
- CLM-VEH-091 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review (score 0.05)
