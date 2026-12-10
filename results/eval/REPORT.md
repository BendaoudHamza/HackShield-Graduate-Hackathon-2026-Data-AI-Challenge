# Rapport d'evaluation VeriClaim

Genere le 2026-12-10T00:15:45 par `python eval/run_eval.py`.

## dev (official 4 cases)

| mesure | valeur |
|---|---|
| n_cases | 4 |
| decision_accuracy | 1.0 |
| route_accuracy | 1.0 |
| automatic_route_precision | 1.0 |
| review_route_precision | 1.0 |
| abstention_or_review_rate | 0.5 |
| decisions_without_valid_citation | 0 |
| citations_existing_in_store | 24/24 |
| supports_actually_supporting | 18/18 |
| required_clauses_cited (dev labels) | 4/4 |
| fraud_review | {"precision": 1.0, "recall": 1.0, "f1": 1.0, "confusion": {"tp": 1, "fp": 0, "fn": 0, "tn": 3}} |
| schema_errors | 0 |
| decision_schema_errors | 0 |
| regenerated_outputs | 0 |
| latency_ms_mean | 67 |
| latency_ms_p95 | 95 |
| agent_failure_rate | {"form": "0/4", "policy": "0/4", "documents": "0/4", "images": "0/4"} |
| fraud_by_score_alone (threshold) | {"precision": 1.0, "recall": 1.0, "f1": 1.0} |

## holdout (12 cases)

| mesure | valeur |
|---|---|
| n_cases | 12 |
| decision_accuracy | 1.0 |
| route_accuracy | 1.0 |
| automatic_route_precision | 1.0 |
| review_route_precision | 1.0 |
| abstention_or_review_rate | 0.5 |
| decisions_without_valid_citation | 0 |
| citations_existing_in_store | 64/64 |
| supports_actually_supporting | 45/45 |
| required_clauses_cited (dev labels) | n/a |
| fraud_review | {"precision": 1.0, "recall": 1.0, "f1": 1.0, "confusion": {"tp": 3, "fp": 0, "fn": 0, "tn": 9}} |
| schema_errors | 0 |
| decision_schema_errors | 0 |
| regenerated_outputs | 0 |
| latency_ms_mean | 153 |
| latency_ms_p95 | 380 |
| agent_failure_rate | {"form": "0/12", "policy": "0/12", "documents": "0/12", "images": "0/12"} |
| fraud_by_score_alone (threshold) | {"precision": 1.0, "recall": 1.0, "f1": 1.0} |

## fraud score distribution

| mesure | valeur |
|---|---|
| scores | [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.2, 0.5325, 0.6425, 0.6447, 0.873] |
| review_threshold | 0.5 |
| not_computed (missing evidence/invalid) | 3 |

## perturbations

| mesure | valeur |
|---|---|
| n | 6 |
| expected_route | 6/6 |
| explained | 6/6 |
| state_persisted | 6/6 |

## traceability

| mesure | valeur |
|---|---|
| arbiter_runs_with_raw_file_access_blocked | True |
| tampered_outputs_rejected | 4/4 |

## document classifier

| mesure | valeur |
|---|---|
| n_documents | 21 |
| accepted_precision (accepted docs that are truly auto quotes) | 1.0 |
| auto_quote_accepted_rate | 0.7 |
| auto_quote_sent_to_manual_review | 0.3 |
| auto_quote_wrongly_rejected | 0 |
| non_auto_rejected_rate | 1.0 |
| non_auto_wrongly_accepted | 0 |
| raw_model_says_quote_on_auto_quotes | 7/10 |
| median_ms_per_doc | 601 |
| confusion (truth->status) | {"auto_quote->accepted": 7, "auto_quote->manual_review": 3, "other->rejected": 11} |

## extraction (cross-check fields, exact match)

| mesure | valeur |
|---|---|
| amount_eur | 11/11 |
| estimate_date | 11/11 |
| zone | 11/11 |

## models unavailable

| mesure | valeur |
|---|---|
| document_model_missing | {"crashed": false, "route": "human_review", "explanation": "Dossier ambigu (repair-estimate.txt : nature du document incertaine, verification humaine requise.) : revue humaine requise avant decision."} |
| vision_model_missing | {"crashed": false, "route": "automatic", "explanation": "Collision couverte (C-01) : sinistre pendant la periode de validite, dommages photographies coherents avec la declaration. Le montant eligible est le montant declare de 1850 EUR, confirme par le devis"} |

## vision on real photos

| mesure | valeur |
|---|---|
| n_photos | 50 |
| sharp_photos_accepted | 50/50 |
| blurred_copies_flagged_low_quality | 50/50 |
| photos_with_>=1_damage_detection | 42/50 |
| damage_detections | 119 |
| detections_localized_by_part_mask | 97/119 |
| median_ms_per_photo_(damage+parts, CPU) | 484 |
| note | No damage ground truth on these photos: detection precision/recall NOT measured here. |

## Cas (dev + holdout)

| split | cas | attendu | obtenu | fraude | citations |
|---|---|---|---|---|---|
| dev | CLM-SYN-001 | automatic / covered | automatic / covered OK | 0.0 | ev-form-incident-date, ev-policy-period, ev-form-declared-amount, ev-pdf-estimate-amount, ev-image-left-damage-1, ev-policy-deductible, C-01, C-05 |
| dev | CLM-SYN-002 | human_review / undetermined | human_review / undetermined OK | None | ev-ingest-missing-repair-estimate, ev-verif-doc-02-f01, C-03 |
| dev | CLM-SYN-003 | fraud_review / undetermined | fraud_review / undetermined OK | 0.873 | ev-form-declared-amount, ev-pdf-estimate-amount, ev-form-incident-date, ev-pdf-estimate-date, ev-form-description, ev-image-left-damage-1, ev-verif-dat-05-f01, ev-verif-fin-04-f03, C-01, C-04 |
| dev | CLM-SYN-004 | automatic / not_covered | automatic / not_covered OK | 0.0 | ev-form-incident-type, ev-policy-coverage, C-02 |
| holdout | HO-01 | automatic / covered | automatic / covered OK | 0.0 | ev-form-incident-date, ev-policy-period, ev-form-declared-amount, ev-pdf-estimate-amount, ev-image-right-damage-1, ev-policy-deductible, C-01, C-05 |
| holdout | HO-02 | automatic / covered | automatic / covered OK | 0.0 | ev-form-incident-date, ev-policy-period, ev-form-declared-amount, ev-pdf-estimate-amount, ev-image-right-damage-1, ev-policy-deductible, C-01, C-05 |
| holdout | HO-03 | automatic / covered | automatic / covered OK | 0.0 | ev-form-incident-date, ev-policy-period, ev-form-declared-amount, ev-pdf-estimate-amount, ev-image-right-damage-1, ev-policy-deductible, C-01, C-05 |
| holdout | HO-04 | human_review / undetermined | human_review / undetermined OK | None | ev-ingest-missing-repair-estimate, ev-verif-doc-02-f01, C-03 |
| holdout | HO-05 | fraud_review / undetermined | fraud_review / undetermined OK | 0.6425 | ev-form-incident-date, ev-pdf-estimate-date, ev-verif-dat-05-f01, C-01, C-04 |
| holdout | HO-06 | fraud_review / undetermined | fraud_review / undetermined OK | 0.5325 | ev-form-declared-amount, ev-pdf-estimate-amount, ev-verif-fin-04-f02, C-01, C-04 |
| holdout | HO-07 | automatic / not_covered | automatic / not_covered OK | 0.0 | ev-form-incident-type, ev-policy-coverage, C-02 |
| holdout | HO-08 | automatic / not_covered | automatic / not_covered OK | 0.0 | ev-form-incident-date, ev-policy-period, C-01 |
| holdout | HO-09 | human_review / undetermined | human_review / undetermined OK | None | ev-pdf-classification, C-03 |
| holdout | HO-10 | human_review / undetermined | human_review / undetermined OK | 0.2 | ev-form-description, ev-image-front-no-damage, ev-image-left-no-damage, C-04 |
| holdout | HO-11 | fraud_review / undetermined | fraud_review / undetermined OK | 0.6447 | ev-form-declared-amount, ev-pdf-estimate-amount, ev-form-description, ev-image-right-damage-1, ev-verif-fin-04-f02, C-01, C-04 |
| holdout | HO-12 | automatic / covered | automatic / covered OK | 0.0 | ev-form-incident-date, ev-policy-period, ev-form-declared-amount, ev-pdf-estimate-amount, ev-image-left-damage-1, ev-policy-deductible, C-01, C-05 |

## Exemples fraude (scores non nuls)

| cas | score | fraude attendue | route | coherence | lecture |
|---|---|---|---|---|---|
| CLM-SYN-003 | 0.873 | True | fraud_review | inconsistent | vrai positif |
| HO-05 | 0.6425 | True | fraud_review | inconsistent | vrai positif |
| HO-06 | 0.5325 | True | fraud_review | inconsistent | vrai positif |
| HO-10 | 0.2 | False | human_review | ambiguous | signal non nul sans fraude attendue (risque de faux positif) |
| HO-11 | 0.6447 | True | fraud_review | inconsistent | vrai positif |

Aucun faux positif ni faux negatif sur la route finale. Le score seul (seuil 0.50) aurait manque HO-05 et HO-06 (0.45) : c'est la regle 'contradiction de gravite haute => inconsistent' qui les envoie en revue fraude.

## Extraction (champs de controle croise)

| fichier | montant | date | zone |
|---|---|---|---|
| data/sample-claim/repair-estimate.txt | OK | OK | OK |
| eval/fixtures/docs/q_garage_fr.txt | OK | OK | OK |
| eval/fixtures/docs/q_bodyshop_en.txt | OK | OK | OK |
| eval/fixtures/docs/q_portiere_fr.txt | OK | OK | OK |
| eval/fixtures/docs/q_official.pdf | OK | OK | OK |
| eval/fixtures/docs/q_official_scan.png | OK | OK | OK |
| eval/fixtures/docs/q_official_scan.pdf | OK | OK | OK |
| eval/holdout/files/q_rear.txt | OK | OK | OK |
| eval/holdout/files/q_right.pdf | OK | OK | OK |
| eval/holdout/files/q_rear_scan.png | OK | OK | OK |
| eval/holdout/files/q_front.txt | OK | OK | OK |

## Perturbations (sur CLM-SYN-001)

| perturbation | attendu | obtenu | explication |
|---|---|---|---|
| Suppression du devis de reparation | human_review | human_review / undetermined | Impossible de prendre une decision complete : une piece justificative requise est manquante ou inexploitable (Aucun devis de reparation n'a  |
| Date du sinistre deplacee apres la date du devis | fraud_review | fraud_review / undetermined | Contradictions materielles detectees : Le devis (2026-11-18) est anterieur au sinistre declare (2026-11-30). | Devis anterieur a l'accident  |
| Date du sinistre deplacee hors de la periode de validite | automatic | automatic / not_covered | Le sinistre du 2027-02-10 est hors de la periode de validite (2026-01-01 - 2026-12-31). La clause C-01 exige un sinistre pendant la periode  |
| Devis remplace par un PDF corrompu | human_review | human_review / undetermined | Impossible de prendre une decision complete : une piece justificative requise est manquante ou inexploitable (Document repair-estimate.pdf i |
| Photo remplacee par une image floue | human_review | human_review / undetermined | Dossier ambigu (Aucun dommage detecte sur les photos fournies alors qu'un choc est declare. | Photo cote gauche de qualite insuffisante : im |
| Devis remplace par un ticket de restaurant | human_review | human_review / undetermined | Impossible de prendre une decision complete : une piece justificative requise est manquante ou inexploitable (restaurant-receipt.txt n'est p |

## Falsification de sorties

| falsification | rejetee | erreurs |
|---|---|---|
| invented_evidence | True | evidence_id ev-invented-123 absent de l'EvidenceStore |
| invented_clause | True | clause C-99 inexistante dans le contrat |
| unsupported_support | True | ev-form-description ne contient pas 'amount_eur' et ne peut pas soutenir la conclusion |
| no_citation | True | decision sans citation |

## Documents

| fichier | format | verite | statut | classe modele | conf | score auto |
|---|---|---|---|---|---|---|
| q_official.txt | txt | auto_quote | accepted | quote | 0.9996 | 9 |
| q_garage_fr.txt | txt | auto_quote | accepted | quote | 0.9996 | 20 |
| q_bodyshop_en.txt | txt | auto_quote | manual_review | work_order | 0.919 | 15 |
| q_parebrise_fr.txt | txt | auto_quote | manual_review | shipping_order | 0.3098 | 12 |
| q_portiere_fr.txt | txt | auto_quote | accepted | quote | 0.9997 | 14 |
| x_restaurant.txt | txt | other | rejected | inventory_report | 0.2447 | 0 |
| x_bank.txt | txt | other | rejected | shipping_order | 0.6997 | 0 |
| x_cv.txt | txt | other | rejected | employment_certificate | 0.5527 | 0 |
| x_academic.txt | txt | other | rejected | payslip | 0.4251 | 0 |
| x_supermarket.txt | txt | other | rejected | shipping_order | 0.9299 | 0 |
| x_web_quote.txt | txt | other | rejected | quote | 0.9936 | 0 |
| x_electronics.txt | txt | other | rejected | invoice | 0.9997 | 0 |
| q_official.pdf | pdf-digital | auto_quote | accepted | quote | 0.9996 | 9 |
| q_garage_fr.pdf | pdf-digital | auto_quote | accepted | quote | 0.9996 | 20 |
| x_restaurant.pdf | pdf-digital | other | rejected | inventory_report | 0.2447 | 0 |
| x_web_quote.pdf | pdf-digital | other | rejected | quote | 0.9936 | 0 |
| q_official_scan.png | png-scan | auto_quote | accepted | quote | 0.9996 | 9 |
| q_bodyshop_en_scan.png | png-scan | auto_quote | manual_review | work_order | 0.919 | 15 |
| x_restaurant_scan.png | png-scan | other | rejected | inventory_report | 0.2259 | 0 |
| x_bank_scan.png | png-scan | other | rejected | shipping_order | 0.6997 | 0 |
| q_official_scan.pdf | pdf-scanned | auto_quote | accepted | quote | 0.9996 | 9 |

## Historique et limites

- Premier passage du holdout : 11/12. HO-03 (devis scanne PNG sans type) etait traite comme une photo. Corrige par une detection de page scannee basee sur le contenu (1/50 photo reelle mal classee comme scan). HO-03 n'est donc plus un cas aveugle.
- Les labels du holdout sont ecrits par l'equipe qui a ecrit les regles : biais possible ; 12 cas, intervalles larges.
- Vision : pas de verite terrain de dommages sur les photos reelles utilisees ; precision/rappel de detection non mesures ici. Valeurs du checkpoint best.pt (validation d'entrainement, non re-mesurees) : mAP50 boite 0.509, masque 0.475.
- Controle 'meme vehicule' par couleur : echec mesure sur 5 voitures achromatiques differentes (non detecte). Le controle de coherence des vues a route ce dossier en revue humaine.
- Poids du score de fraude fixes a la main (pas de donnees de fraude labellisees).
