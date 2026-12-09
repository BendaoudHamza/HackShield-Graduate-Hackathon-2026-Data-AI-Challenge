# Evaluation VeriClaim - split `test` (96 dossiers)

Empreinte du code evalue (SHA-256) : `e941056d421f6f53412777a955f0fc44858ea617db8e0a85c55a4735bcb9a6aa`

## Synthese avec intervalles de confiance a 95 %

Bootstrap percentile (2000 reechantillonnages des dossiers, graine 0). Les intervalles larges refletent la petite taille de l'echantillon.

| Metrique | Valeur | IC 95 % |
| --- | ---: | ---: |
| decision_accuracy | 0.646 | [0.552 ; 0.74] |
| route_accuracy | 0.531 | [0.427 ; 0.625] |
| joint_accuracy | 0.531 | [0.427 ; 0.625] |
| human_review_rate | 0.781 | [0.698 ; 0.865] |
| automatic_precision | 0.905 | [0.75 ; 1.0] |
| fraud_precision | 1.0 | [1.0 ; 1.0] |
| fraud_recall | 0.48 | [0.28 ; 0.68] |
| fraud_f1 | 0.649 | [0.438 ; 0.81] |

Intervalles de Wilson (proportions k/n ; recommandes quand il y a 0 erreur, cas ou le bootstrap donne un intervalle degenere) :

| Metrique | k/n | IC 95 % Wilson |
| --- | ---: | ---: |
| joint_accuracy | 51/96 | [0.432 ; 0.628] |
| automatic_precision | 19/21 | [0.711 ; 0.973] |
| fraud_precision | 12/12 | [0.757 ; 1.0] |
| fraud_recall | 12/25 | [0.3 ; 0.665] |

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
| Exactitude de la decision | 64.6 % |
| Exactitude du routage | 53.1 % |
| Exactitude conjointe (decision + route) | 53.1 % |
| Taux de revue humaine (predit / attendu) | 78.1 % / 46.9 % |
| Taux d'automatisation | 21.9 % |
| Precision des decisions automatiques | 90.5 % |
| Decisions automatiques erronees (dangereuses) | 2 |
| Renvois prudents a un humain (attendu automatique) | 32 |

Matrice de confusion du routage (lignes = attendu, colonnes = predit) :

| attendu \ predit | automatic | human_review | fraud_review |
| --- | ---: | ---: | ---: |
| automatic | 19 | 32 | 0 |
| human_review | 0 | 20 | 0 |
| fraud_review | 2 | 11 | 12 |

| Route | Precision | Rappel | F1 | Support |
| --- | ---: | ---: | ---: | ---: |
| automatic | 0.905 | 0.373 | 0.528 | 51 |
| human_review | 0.317 | 1.000 | 0.482 | 20 |
| fraud_review | 1.000 | 0.480 | 0.649 | 25 |

## Citations et tracabilite

- Decisions sans citation inexistante : 100.0 %
- Decisions finales avec preuve ET clause valides : 100.0 %
- Clauses requises citees (tous dossiers) : 53.1 %
- Clauses requises citees (route correcte) : 100.0 %
- Montant eligible exact (couverts predits couverts, n=5) : 100.0 %

## Fraude

Definition : positif = route fraud_review ; label = scenario de fraude injecte.

| TP | FP | FN | TN | Precision | Rappel | F1 | ROC-AUC (score) |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 12 | 0 | 13 | 71 | 1.000 | 0.480 | 0.649 | 0.834 |

Score moyen : fraude 0.331 / legitime 0.079.

Balayage du seuil sur le score (analyse seulement, le seuil 0.5 a ete fixe avant le test) :

| Seuil | Precision | Rappel | F1 | Signales |
| ---: | ---: | ---: | ---: | ---: |
| 0.2 | 0.652 | 0.600 | 0.625 | 23 |
| 0.3 | 1.000 | 0.520 | 0.684 | 13 |
| 0.4 | 1.000 | 0.440 | 0.611 | 11 |
| 0.5 | 1.000 | 0.160 | 0.276 | 4 |
| 0.6 | 1.000 | 0.120 | 0.214 | 3 |
| 0.7 | 1.000 | 0.120 | 0.214 | 3 |

## Extraction par champ

| Champ | Exactitude | n |
| --- | ---: | ---: |
| estimate_amount | 52.8 % | 89 |
| estimate_date | 85.4 % | 89 |
| estimate_amount_pdf | 55.2 % | 29 |
| incident_type_all | 90.6 % | 96 |
| incident_type_inferred | 60.9 % | 23 |
| image_damaged_svg | 50.0 % | 86 |
| image_damaged_photo | 0.0 % | 5 |

## Exploitation

- Latence par dossier : moyenne 16.91 ms, p50 11.64 ms, p95 20.47 ms, max 433.27 ms
- Cout estime : 2.3e-07 USD / dossier (CPU seul, 0.05 USD/vCPU-h, 0 appel API payant)
- Etats d'erreur emis : {'extraction_failed': 72, 'needs_human_review': 75, 'low_quality': 4}

| Etape | Executions | Taux d'echec | Duree moyenne (ms) |
| --- | ---: | ---: | ---: |
| intake | 96 | 0.0 % | 2.31 |
| form_agent | 96 | 0.0 % | 0.16 |
| policy_agent | 96 | 0.0 % | 0.1 |
| image_agent | 96 | 0.0 % | 1.16 |
| document_agent | 96 | 0.0 % | 5.37 |
| consistency_audit | 96 | 0.0 % | 0.12 |
| fraud_aggregator | 96 | 0.0 % | 0.03 |
| schema_validation | 96 | 0.0 % | 0.0 |
| contract_retrieval | 96 | 0.0 % | 6.28 |
| arbiter | 96 | 0.0 % | 0.09 |
| citation_validation | 96 | 0.0 % | 0.04 |

## Resultats par scenario

| Scenario | n | Route correcte | Decision + route correctes |
| --- | ---: | ---: | ---: |
| covered_clean | 16 | 2/16 | 2/16 |
| covered_late_declared | 4 | 1/4 | 1/4 |
| covered_minor_gap | 6 | 0/6 | 0/6 |
| covered_new_policy | 5 | 2/5 | 2/5 |
| covered_raster_photo | 5 | 0/5 | 0/5 |
| fraud_combined | 4 | 4/4 | 4/4 |
| fraud_estimate_before | 6 | 5/6 | 5/6 |
| fraud_inflated_amount | 7 | 2/7 | 2/7 |
| fraud_subtle | 3 | 0/3 | 0/3 |
| fraud_zone_mismatch | 5 | 1/5 | 1/5 |
| mechanical_exclusion | 7 | 7/7 | 7/7 |
| missing_estimate | 7 | 7/7 | 7/7 |
| missing_photo | 5 | 5/5 | 5/5 |
| no_collision_coverage | 4 | 4/4 | 4/4 |
| outside_policy_period | 4 | 3/4 | 3/4 |
| photo_shows_no_damage | 4 | 4/4 | 4/4 |
| unreadable_photo | 4 | 4/4 | 4/4 |

## Erreurs (toutes)

| Dossier | Scenario | Attendu | Predit | Fraude | Cause (extrait) |
| --- | --- | --- | --- | ---: | --- |
| CLM-TEST-001 | covered_new_policy | covered/automatic | undetermined/human_review | 0.27 | extraction_failed@document_agent: Extraction partielle de devis.txt : champ(s) absent(s) ['montant']. |
| CLM-TEST-002 | covered_clean | covered/automatic | undetermined/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.txt : champ(s) absent(s) ['zone']. |
| CLM-TEST-006 | covered_minor_gap | covered/automatic | undetermined/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.pdf : champ(s) absent(s) ['montant', 'date']. |
| CLM-TEST-009 | covered_clean | covered/automatic | undetermined/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.pdf : champ(s) absent(s) ['montant']. |
| CLM-TEST-010 | covered_clean | covered/automatic | undetermined/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.pdf : champ(s) absent(s) ['montant', 'zone']. |
| CLM-TEST-013 | covered_minor_gap | covered/automatic | undetermined/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.txt : champ(s) absent(s) ['date', 'zone']. |
| CLM-TEST-015 | covered_new_policy | covered/automatic | undetermined/human_review | 0.27 | extraction_failed@document_agent: Extraction partielle de devis.pdf : champ(s) absent(s) ['montant', 'zone']. |
| CLM-TEST-019 | covered_clean | covered/automatic | undetermined/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.txt : champ(s) absent(s) ['montant']. |
| CLM-TEST-022 | covered_clean | covered/automatic | undetermined/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.txt : champ(s) absent(s) ['date', 'zone']. |
| CLM-TEST-025 | fraud_subtle | undetermined/fraud_review | undetermined/human_review | 0.27 | needs_human_review@arbiter: Transmis en revue humaine : photo exploitable montrant le dommage. |
| CLM-TEST-026 | covered_raster_photo | covered/automatic | undetermined/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.txt : champ(s) absent(s) ['montant']. |
| CLM-TEST-027 | fraud_inflated_amount | undetermined/fraud_review | undetermined/human_review | 0.14 | extraction_failed@document_agent: Extraction partielle de devis.txt : champ(s) absent(s) ['montant', 'zone']. |
| CLM-TEST-030 | fraud_inflated_amount | undetermined/fraud_review | undetermined/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.txt : champ(s) absent(s) ['montant', 'zone']. |
| CLM-TEST-031 | fraud_subtle | undetermined/fraud_review | undetermined/human_review | 0.27 | extraction_failed@document_agent: Extraction partielle de devis.txt : champ(s) absent(s) ['montant', 'zone']. |
| CLM-TEST-032 | fraud_zone_mismatch | undetermined/fraud_review | covered/automatic | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.txt : champ(s) absent(s) ['zone']. |
| CLM-TEST-033 | covered_minor_gap | covered/automatic | undetermined/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.txt : champ(s) absent(s) ['date', 'zone']. |
| CLM-TEST-036 | fraud_inflated_amount | undetermined/fraud_review | undetermined/human_review | 0.14 | extraction_failed@document_agent: Extraction partielle de devis.txt : champ(s) absent(s) ['montant']. |
| CLM-TEST-038 | covered_clean | covered/automatic | undetermined/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.txt : champ(s) absent(s) ['montant']. |
| CLM-TEST-039 | covered_raster_photo | covered/automatic | undetermined/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.txt : champ(s) absent(s) ['montant', 'zone']. |
| CLM-TEST-040 | fraud_estimate_before | undetermined/fraud_review | undetermined/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.pdf : champ(s) absent(s) ['date', 'zone']. |
| CLM-TEST-047 | covered_new_policy | covered/automatic | undetermined/human_review | 0.27 | extraction_failed@document_agent: Extraction partielle de devis.pdf : champ(s) absent(s) ['montant']. |
| CLM-TEST-049 | fraud_zone_mismatch | undetermined/fraud_review | covered/automatic | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.pdf : champ(s) absent(s) ['zone']. |
| CLM-TEST-050 | covered_minor_gap | covered/automatic | undetermined/human_review | 0.05 | needs_human_review@arbiter: Transmis en revue humaine : photo exploitable montrant le dommage. |
| CLM-TEST-055 | fraud_inflated_amount | undetermined/fraud_review | undetermined/human_review | 0.14 | extraction_failed@document_agent: Extraction partielle de devis.txt : champ(s) absent(s) ['montant']. |
| CLM-TEST-056 | covered_late_declared | covered/automatic | undetermined/human_review | 0.14 | extraction_failed@document_agent: Extraction partielle de devis.pdf : champ(s) absent(s) ['montant']. |
| CLM-TEST-058 | covered_minor_gap | covered/automatic | undetermined/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.txt : champ(s) absent(s) ['montant', 'zone']. |
| CLM-TEST-059 | covered_raster_photo | covered/automatic | undetermined/human_review | 0.05 | needs_human_review@arbiter: Transmis en revue humaine : photo exploitable montrant le dommage. |
| CLM-TEST-060 | covered_raster_photo | covered/automatic | undetermined/human_review | 0.05 | needs_human_review@arbiter: Transmis en revue humaine : photo exploitable montrant le dommage. |
| CLM-TEST-061 | covered_clean | covered/automatic | undetermined/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.txt : champ(s) absent(s) ['montant', 'date']. |
| CLM-TEST-062 | covered_minor_gap | covered/automatic | undetermined/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.txt : champ(s) absent(s) ['zone']. |
| CLM-TEST-064 | covered_clean | covered/automatic | undetermined/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.pdf : champ(s) absent(s) ['montant']. |
| CLM-TEST-068 | covered_raster_photo | covered/automatic | undetermined/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.pdf : champ(s) absent(s) ['date', 'zone']. |
| CLM-TEST-072 | outside_policy_period | not_covered/automatic | undetermined/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.txt : champ(s) absent(s) ['zone']. |
| CLM-TEST-073 | covered_clean | covered/automatic | undetermined/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.txt : champ(s) absent(s) ['zone']. |
| CLM-TEST-075 | covered_clean | covered/automatic | undetermined/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.pdf : champ(s) absent(s) ['montant']. |
| CLM-TEST-077 | covered_clean | covered/automatic | undetermined/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.pdf : champ(s) absent(s) ['date']. |
| CLM-TEST-078 | covered_clean | covered/automatic | undetermined/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.txt : champ(s) absent(s) ['montant']. |
| CLM-TEST-079 | covered_clean | covered/automatic | undetermined/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.pdf : champ(s) absent(s) ['montant']. |
| CLM-TEST-080 | covered_late_declared | covered/automatic | undetermined/human_review | 0.14 | extraction_failed@document_agent: Extraction partielle de devis.txt : champ(s) absent(s) ['montant', 'date', 'zone']. |
| CLM-TEST-084 | fraud_zone_mismatch | undetermined/fraud_review | undetermined/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.txt : champ(s) absent(s) ['zone']. |
| CLM-TEST-085 | fraud_zone_mismatch | undetermined/fraud_review | undetermined/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.txt : champ(s) absent(s) ['montant', 'zone']. |
| CLM-TEST-088 | fraud_subtle | undetermined/fraud_review | undetermined/human_review | 0.35 | extraction_failed@document_agent: Extraction partielle de devis.txt : champ(s) absent(s) ['montant', 'zone']. |
| CLM-TEST-090 | covered_late_declared | covered/automatic | undetermined/human_review | 0.14 | needs_human_review@arbiter: Transmis en revue humaine : photo exploitable montrant le dommage. |
| CLM-TEST-091 | covered_clean | covered/automatic | undetermined/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.txt : champ(s) absent(s) ['zone']. |
| CLM-TEST-094 | fraud_inflated_amount | undetermined/fraud_review | undetermined/human_review | 0.14 | extraction_failed@document_agent: Extraction partielle de devis.txt : champ(s) absent(s) ['montant', 'date', 'zone']. |
