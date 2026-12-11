# Erreurs par etape : impact de la vision sur la decision finale (photos VehiDE reelles)

| Vision | Decision + routage corrects | Decisions auto fausses | Taux de revue humaine | Fraude F1 |
|---|---|---|---|---|
| Parfaite (annotations) | 100.0 % | 0 | 66.7 % | 1.0 |
| Modele entraine | 82.5 % | 0 | 80.8 % | 0.896 |
| Aucune | 50.0 % | 0 | 100.0 % | 0.8 |

Cout des erreurs de vision = 17.5 points de decision+routage (oracle moins modele).

## Erreurs du modele entraine

- CLM-VEH-029 [inflated_vs_photo] attendu undetermined/fraud_review, obtenu undetermined/human_review
- CLM-VEH-113 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review
- CLM-VEH-018 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review
- CLM-VEH-010 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review
- CLM-VEH-085 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review
- CLM-VEH-099 [clean_covered] attendu covered/automatic, obtenu undetermined/fraud_review
- CLM-VEH-087 [clean_covered] attendu covered/automatic, obtenu undetermined/fraud_review
- CLM-VEH-038 [inflated_vs_photo] attendu undetermined/fraud_review, obtenu undetermined/human_review
- CLM-VEH-119 [clean_covered] attendu covered/automatic, obtenu undetermined/fraud_review
- CLM-VEH-006 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review
- CLM-VEH-027 [inflated_vs_photo] attendu undetermined/fraud_review, obtenu undetermined/human_review
- CLM-VEH-007 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review
- CLM-VEH-105 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review
- CLM-VEH-109 [clean_covered] attendu covered/automatic, obtenu undetermined/fraud_review
- CLM-VEH-017 [clean_covered] attendu covered/automatic, obtenu undetermined/fraud_review
- CLM-VEH-012 [clean_covered] attendu covered/automatic, obtenu undetermined/fraud_review
- CLM-VEH-015 [clean_covered] attendu covered/automatic, obtenu undetermined/human_review
- CLM-VEH-095 [clean_covered] attendu covered/automatic, obtenu undetermined/fraud_review
- CLM-VEH-040 [inflated_vs_photo] attendu undetermined/fraud_review, obtenu undetermined/human_review
- CLM-VEH-001 [clean_covered] attendu covered/automatic, obtenu undetermined/fraud_review
- CLM-VEH-091 [clean_covered] attendu covered/automatic, obtenu undetermined/fraud_review
