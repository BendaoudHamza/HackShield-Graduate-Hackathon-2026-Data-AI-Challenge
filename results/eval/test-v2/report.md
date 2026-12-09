# Evaluation VeriClaim - split `test-v2` (96 dossiers)

Empreinte du code evalue (SHA-256) : `68fdae8cdb76b511ae39dd4d0b747d6f2a305efc24e0a090d864222474f03902`

## Synthese avec intervalles de confiance a 95 %

Bootstrap percentile (2000 reechantillonnages des dossiers, graine 0). Les intervalles larges refletent la petite taille de l'echantillon.

| Metrique | Valeur | IC 95 % |
| --- | ---: | ---: |
| decision_accuracy | 0.854 | [0.781 ; 0.927] |
| route_accuracy | 0.781 | [0.698 ; 0.865] |
| joint_accuracy | 0.771 | [0.688 ; 0.854] |
| human_review_rate | 0.594 | [0.5 ; 0.688] |
| automatic_precision | 0.949 | [0.867 ; 1.0] |
| fraud_precision | 1.0 | [1.0 ; 1.0] |
| fraud_recall | 0.72 | [0.524 ; 0.895] |
| fraud_f1 | 0.837 | [0.688 ; 0.944] |

Intervalles de Wilson (proportions k/n ; recommandes quand il y a 0 erreur, cas ou le bootstrap donne un intervalle degenere) :

| Metrique | k/n | IC 95 % Wilson |
| --- | ---: | ---: |
| joint_accuracy | 74/96 | [0.677 ; 0.844] |
| automatic_precision | 37/39 | [0.831 ; 0.986] |
| fraud_precision | 18/18 | [0.824 ; 1.0] |
| fraud_recall | 18/25 | [0.524 ; 0.857] |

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
| Exactitude de la decision | 85.4 % |
| Exactitude du routage | 78.1 % |
| Exactitude conjointe (decision + route) | 77.1 % |
| Taux de revue humaine (predit / attendu) | 59.4 % / 46.9 % |
| Taux d'automatisation | 40.6 % |
| Precision des decisions automatiques | 94.9 % |
| Decisions automatiques erronees (dangereuses) | 2 |
| Renvois prudents a un humain (attendu automatique) | 13 |

Matrice de confusion du routage (lignes = attendu, colonnes = predit) :

| attendu \ predit | automatic | human_review | fraud_review |
| --- | ---: | ---: | ---: |
| automatic | 38 | 13 | 0 |
| human_review | 1 | 19 | 0 |
| fraud_review | 0 | 7 | 18 |

| Route | Precision | Rappel | F1 | Support |
| --- | ---: | ---: | ---: | ---: |
| automatic | 0.974 | 0.745 | 0.844 | 51 |
| human_review | 0.487 | 0.950 | 0.644 | 20 |
| fraud_review | 1.000 | 0.720 | 0.837 | 25 |

## Citations et tracabilite

- Decisions sans citation inexistante : 100.0 %
- Decisions finales avec preuve ET clause valides : 100.0 %
- Clauses requises citees (tous dossiers) : 88.5 %
- Clauses requises citees (route correcte) : 98.7 %
- Montant eligible exact (couverts predits couverts, n=30) : 100.0 %

## Fraude

Definition : positif = route fraud_review ; label = scenario de fraude injecte.

| TP | FP | FN | TN | Precision | Rappel | F1 | ROC-AUC (score) |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 18 | 0 | 7 | 71 | 1.000 | 0.720 | 0.837 | 0.895 |

Score moyen : fraude 0.453 / legitime 0.089.

Balayage du seuil sur le score (analyse seulement, le seuil 0.5 a ete fixe avant le test) :

| Seuil | Precision | Rappel | F1 | Signales |
| ---: | ---: | ---: | ---: | ---: |
| 0.2 | 0.677 | 0.840 | 0.750 | 31 |
| 0.3 | 0.955 | 0.840 | 0.894 | 22 |
| 0.4 | 0.952 | 0.800 | 0.870 | 21 |
| 0.5 | 0.800 | 0.160 | 0.267 | 5 |
| 0.6 | 1.000 | 0.160 | 0.276 | 4 |
| 0.7 | 1.000 | 0.160 | 0.276 | 4 |

## Extraction par champ

| Champ | Exactitude | n |
| --- | ---: | ---: |
| estimate_amount | 100.0 % | 89 |
| estimate_date | 100.0 % | 89 |
| estimate_amount_pdf | 100.0 % | 38 |
| incident_type_all | 97.9 % | 96 |
| incident_type_inferred | 92.0 % | 25 |
| image_damaged_svg | 100.0 % | 87 |
| image_damaged_photo | 0.0 % | 5 |

## Exploitation

- Latence par dossier : moyenne 44.99 ms, p50 33.49 ms, p95 74.4 ms, max 463.11 ms
- Cout estime : 6.2e-07 USD / dossier (CPU seul, 0.05 USD/vCPU-h, 0 appel API payant)
- Etats d'erreur emis : {'needs_human_review': 57, 'low_quality': 4, 'extraction_failed': 22}

| Etape | Executions | Taux d'echec | Duree moyenne (ms) |
| --- | ---: | ---: | ---: |
| intake | 96 | 0.0 % | 2.49 |
| form_agent | 96 | 0.0 % | 0.2 |
| policy_agent | 96 | 0.0 % | 0.11 |
| image_agent | 96 | 0.0 % | 14.28 |
| document_agent | 96 | 0.0 % | 18.74 |
| consistency_audit | 96 | 0.0 % | 0.19 |
| fraud_aggregator | 96 | 0.0 % | 0.03 |
| schema_validation | 96 | 0.0 % | 0.0 |
| contract_retrieval | 96 | 0.0 % | 7.23 |
| arbiter | 96 | 0.0 % | 0.12 |
| citation_validation | 96 | 0.0 % | 0.03 |

## Resultats par scenario

| Scenario | n | Route correcte | Decision + route correctes |
| --- | ---: | ---: | ---: |
| covered_clean | 16 | 12/16 | 11/16 |
| covered_late_declared | 4 | 4/4 | 4/4 |
| covered_minor_gap | 6 | 4/6 | 4/6 |
| covered_new_policy | 5 | 3/5 | 3/5 |
| covered_raster_photo | 5 | 0/5 | 0/5 |
| fraud_combined | 4 | 4/4 | 4/4 |
| fraud_estimate_before | 6 | 6/6 | 6/6 |
| fraud_inflated_amount | 7 | 7/7 | 7/7 |
| fraud_subtle | 3 | 0/3 | 0/3 |
| fraud_zone_mismatch | 5 | 1/5 | 1/5 |
| mechanical_exclusion | 7 | 7/7 | 7/7 |
| missing_estimate | 7 | 7/7 | 7/7 |
| missing_photo | 5 | 5/5 | 5/5 |
| no_collision_coverage | 4 | 4/4 | 4/4 |
| outside_policy_period | 4 | 4/4 | 4/4 |
| photo_shows_no_damage | 4 | 3/4 | 3/4 |
| unreadable_photo | 4 | 4/4 | 4/4 |

## Erreurs (toutes)

| Dossier | Scenario | Attendu | Predit | Fraude | Cause (extrait) |
| --- | --- | --- | --- | ---: | --- |
| CLM-TEST-V2-001 | photo_shows_no_damage | undetermined/human_review | not_covered/automatic | 0.24 | Sinistre non couvert : panne mecanique sans collision, exclue de la garantie collision (C-02). |
| CLM-TEST-V2-004 | fraud_subtle | undetermined/fraud_review | covered/human_review | 0.42 | needs_human_review@arbiter: Collision couverte. Montant eligible : devis de 8250 EUR moins la franchise de 150 EUR, soit 8100 EUR. Propositi |
| CLM-TEST-V2-005 | covered_raster_photo | covered/automatic | undetermined/human_review | 0.05 | needs_human_review@arbiter: Transmis en revue humaine : photo exploitable montrant le dommage. |
| CLM-TEST-V2-009 | covered_raster_photo | covered/automatic | undetermined/human_review | 0.05 | needs_human_review@arbiter: Transmis en revue humaine : photo exploitable montrant le dommage. |
| CLM-TEST-V2-013 | covered_clean | covered/automatic | covered/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.txt : champ(s) absent(s) ['zone']. |
| CLM-TEST-V2-029 | fraud_zone_mismatch | undetermined/fraud_review | covered/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.txt : champ(s) absent(s) ['zone']. |
| CLM-TEST-V2-042 | fraud_zone_mismatch | undetermined/fraud_review | covered/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.txt : champ(s) absent(s) ['zone']. |
| CLM-TEST-V2-043 | covered_clean | covered/automatic | covered/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.txt : champ(s) absent(s) ['zone']. |
| CLM-TEST-V2-046 | covered_raster_photo | covered/automatic | undetermined/human_review | 0.05 | needs_human_review@arbiter: Transmis en revue humaine : photo exploitable montrant le dommage. |
| CLM-TEST-V2-050 | fraud_subtle | undetermined/fraud_review | covered/human_review | 0.42 | needs_human_review@arbiter: Collision couverte. Montant eligible : devis de 9390 EUR moins la franchise de 300 EUR, soit 9090 EUR. Propositi |
| CLM-TEST-V2-057 | covered_new_policy | covered/automatic | covered/human_review | 0.27 | extraction_failed@document_agent: Extraction partielle de devis.pdf : champ(s) absent(s) ['zone']. |
| CLM-TEST-V2-059 | fraud_zone_mismatch | undetermined/fraud_review | covered/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.txt : champ(s) absent(s) ['zone']. |
| CLM-TEST-V2-060 | covered_raster_photo | covered/automatic | undetermined/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.txt : champ(s) absent(s) ['zone']. |
| CLM-TEST-V2-061 | covered_clean | covered/automatic | covered/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.txt : champ(s) absent(s) ['zone']. |
| CLM-TEST-V2-067 | covered_clean | covered/automatic | covered/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.txt : champ(s) absent(s) ['zone']. |
| CLM-TEST-V2-075 | covered_minor_gap | covered/automatic | covered/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.txt : champ(s) absent(s) ['zone']. |
| CLM-TEST-V2-079 | covered_clean | covered/automatic | not_covered/automatic | 0.05 | Sinistre non couvert : panne mecanique sans collision, exclue de la garantie collision (C-02). |
| CLM-TEST-V2-081 | fraud_zone_mismatch | undetermined/fraud_review | covered/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.pdf : champ(s) absent(s) ['zone']. |
| CLM-TEST-V2-088 | covered_new_policy | covered/automatic | covered/human_review | 0.27 | extraction_failed@document_agent: Extraction partielle de devis.pdf : champ(s) absent(s) ['zone']. |
| CLM-TEST-V2-089 | covered_raster_photo | covered/automatic | undetermined/human_review | 0.05 | needs_human_review@arbiter: Transmis en revue humaine : photo exploitable montrant le dommage. |
| CLM-TEST-V2-093 | fraud_subtle | undetermined/fraud_review | covered/human_review | 0.42 | needs_human_review@arbiter: Collision couverte. Montant eligible : devis de 8570 EUR moins la franchise de 750 EUR, soit 7820 EUR. Propositi |
| CLM-TEST-V2-095 | covered_minor_gap | covered/automatic | covered/human_review | 0.05 | extraction_failed@document_agent: Extraction partielle de devis.txt : champ(s) absent(s) ['zone']. |
