# Evaluation VeriClaim - split `dev` (48 dossiers)

Empreinte du code evalue (SHA-256) : `e941056d421f6f53412777a955f0fc44858ea617db8e0a85c55a4735bcb9a6aa`

## Synthese avec intervalles de confiance a 95 %

Bootstrap percentile (2000 reechantillonnages des dossiers, graine 0). Les intervalles larges refletent la petite taille de l'echantillon.

| Metrique | Valeur | IC 95 % |
| --- | ---: | ---: |
| decision_accuracy | 0.938 | [0.854 ; 1.0] |
| route_accuracy | 0.938 | [0.854 ; 1.0] |
| joint_accuracy | 0.938 | [0.854 ; 1.0] |
| human_review_rate | 0.458 | [0.312 ; 0.604] |
| automatic_precision | 1.0 | [1.0 ; 1.0] |
| fraud_precision | 1.0 | [1.0 ; 1.0] |
| fraud_recall | 0.909 | [0.7 ; 1.0] |
| fraud_f1 | 0.952 | [0.824 ; 1.0] |

Intervalles de Wilson (proportions k/n ; recommandes quand il y a 0 erreur, cas ou le bootstrap donne un intervalle degenere) :

| Metrique | k/n | IC 95 % Wilson |
| --- | ---: | ---: |
| joint_accuracy | 45/48 | [0.832 ; 0.979] |
| automatic_precision | 26/26 | [0.871 ; 1.0] |
| fraud_precision | 10/10 | [0.722 ; 1.0] |
| fraud_recall | 10/11 | [0.623 ; 0.984] |

## Cas officiels imposes (data/synthetic-dataset)

| Dossier | Attendu (decision/route/risque) | Predit | Clauses requises | Conforme |
| --- | --- | --- | --- | :---: |
| CLM-SYN-001 | covered/automatic/low | covered/automatic/low | C-01, C-05 | oui |
| CLM-SYN-002 | undetermined/human_review/unknown | undetermined/human_review/unknown | C-03 | oui |
| CLM-SYN-003 | undetermined/fraud_review/high | undetermined/fraud_review/high | C-01, C-04 | oui |
| CLM-SYN-004 | not_covered/automatic/low | not_covered/automatic/low | C-02 | oui |

## Decision et routage

| Metrique | Valeur |
| --- | ---: |
| Exactitude de la decision | 93.8 % |
| Exactitude du routage | 93.8 % |
| Exactitude conjointe (decision + route) | 93.8 % |
| Taux de revue humaine (predit / attendu) | 45.8 % / 41.7 % |
| Taux d'automatisation | 54.2 % |
| Precision des decisions automatiques | 100.0 % |
| Decisions automatiques erronees (dangereuses) | 0 |
| Renvois prudents a un humain (attendu automatique) | 2 |

Matrice de confusion du routage (lignes = attendu, colonnes = predit) :

| attendu \ predit | automatic | human_review | fraud_review |
| --- | ---: | ---: | ---: |
| automatic | 26 | 2 | 0 |
| human_review | 0 | 9 | 0 |
| fraud_review | 0 | 1 | 10 |

| Route | Precision | Rappel | F1 | Support |
| --- | ---: | ---: | ---: | ---: |
| automatic | 1.000 | 0.929 | 0.963 | 28 |
| human_review | 0.750 | 1.000 | 0.857 | 9 |
| fraud_review | 1.000 | 0.909 | 0.952 | 11 |

## Citations et tracabilite

- Decisions sans citation inexistante : 100.0 %
- Decisions finales avec preuve ET clause valides : 100.0 %
- Clauses requises citees (tous dossiers) : 95.8 %
- Clauses requises citees (route correcte) : 100.0 %
- Montant eligible exact (couverts predits couverts, n=19) : 100.0 %

## Fraude

Definition : positif = route fraud_review ; label = scenario de fraude injecte.

| TP | FP | FN | TN | Precision | Rappel | F1 | ROC-AUC (score) |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 | 0 | 1 | 37 | 1.000 | 0.909 | 0.952 | 1.0 |

Score moyen : fraude 0.512 / legitime 0.077.

Balayage du seuil sur le score (analyse seulement, le seuil 0.5 a ete fixe avant le test) :

| Seuil | Precision | Rappel | F1 | Signales |
| ---: | ---: | ---: | ---: | ---: |
| 0.2 | 0.733 | 1.000 | 0.846 | 15 |
| 0.3 | 1.000 | 1.000 | 1.000 | 11 |
| 0.4 | 1.000 | 0.818 | 0.900 | 9 |
| 0.5 | 1.000 | 0.182 | 0.308 | 2 |
| 0.6 | 1.000 | 0.182 | 0.308 | 2 |
| 0.7 | 1.000 | 0.182 | 0.308 | 2 |

## Extraction par champ

| Champ | Exactitude | n |
| --- | ---: | ---: |
| estimate_amount | 100.0 % | 45 |
| estimate_date | 100.0 % | 45 |
| estimate_amount_pdf | 100.0 % | 24 |
| incident_type_all | 100.0 % | 48 |
| incident_type_inferred | 100.0 % | 10 |
| image_damaged_svg | 100.0 % | 49 |
| image_damaged_photo | 0.0 % | 2 |

## Exploitation

- Latence par dossier : moyenne 20.91 ms, p50 11.86 ms, p95 22.34 ms, max 431.86 ms
- Cout estime : 2.9e-07 USD / dossier (CPU seul, 0.05 USD/vCPU-h, 0 appel API payant)
- Etats d'erreur emis : {'needs_human_review': 22, 'extraction_failed': 3, 'low_quality': 2}

| Etape | Executions | Taux d'echec | Duree moyenne (ms) |
| --- | ---: | ---: | ---: |
| intake | 48 | 0.0 % | 2.12 |
| form_agent | 48 | 0.0 % | 0.13 |
| policy_agent | 48 | 0.0 % | 0.09 |
| image_agent | 48 | 0.0 % | 1.17 |
| document_agent | 48 | 0.0 % | 10.04 |
| consistency_audit | 48 | 0.0 % | 0.09 |
| fraud_aggregator | 48 | 0.0 % | 0.02 |
| schema_validation | 48 | 0.0 % | 0.0 |
| contract_retrieval | 48 | 0.0 % | 5.7 |
| arbiter | 48 | 0.0 % | 0.09 |
| citation_validation | 48 | 0.0 % | 0.06 |

## Resultats par scenario

| Scenario | n | Route correcte | Decision + route correctes |
| --- | ---: | ---: | ---: |
| covered_clean | 12 | 12/12 | 12/12 |
| covered_late_declared | 2 | 2/2 | 2/2 |
| covered_minor_gap | 3 | 3/3 | 3/3 |
| covered_new_policy | 2 | 2/2 | 2/2 |
| covered_raster_photo | 2 | 0/2 | 0/2 |
| fraud_combined | 2 | 2/2 | 2/2 |
| fraud_estimate_before | 3 | 3/3 | 3/3 |
| fraud_inflated_amount | 3 | 3/3 | 3/3 |
| fraud_subtle | 1 | 0/1 | 0/1 |
| fraud_zone_mismatch | 2 | 2/2 | 2/2 |
| mechanical_exclusion | 3 | 3/3 | 3/3 |
| missing_estimate | 3 | 3/3 | 3/3 |
| missing_photo | 2 | 2/2 | 2/2 |
| no_collision_coverage | 2 | 2/2 | 2/2 |
| outside_policy_period | 2 | 2/2 | 2/2 |
| photo_shows_no_damage | 2 | 2/2 | 2/2 |
| unreadable_photo | 2 | 2/2 | 2/2 |

## Erreurs (toutes)

| Dossier | Scenario | Attendu | Predit | Fraude | Cause (extrait) |
| --- | --- | --- | --- | ---: | --- |
| CLM-DEV-011 | fraud_subtle | undetermined/fraud_review | covered/human_review | 0.42 | needs_human_review@arbiter: Collision couverte. Montant eligible : devis de 8110 EUR moins la franchise de 750 EUR, soit 7360 EUR. Propositi |
| CLM-DEV-017 | covered_raster_photo | covered/automatic | undetermined/human_review | 0.05 | needs_human_review@arbiter: Transmis en revue humaine : photo exploitable montrant le dommage. |
| CLM-DEV-048 | covered_raster_photo | covered/automatic | undetermined/human_review | 0.05 | needs_human_review@arbiter: Transmis en revue humaine : photo exploitable montrant le dommage. |
