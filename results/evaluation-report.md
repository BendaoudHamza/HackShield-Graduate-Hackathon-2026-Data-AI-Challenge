# VeriClaim - Rapport d'Evaluation

- **Date (UTC)** : `2026-12-09T14:41:17.770418+00:00`
- **Mode** : `fallback_deterministic` (`deterministic-local`)
- **Jeu de test** : 4 cas synthetiques (`data/synthetic-dataset/claims.json`)

## 1. Metriques Decision, Routage et Citations

| Metrique | Valeur |
| --- | ---: |
| Exactitude des decisions | **100.0 %** |
| Exactitude du routage (auto / humain / fraude) | **100.0 %** |
| Taux de revue humaine / abstention | 50.0 % |
| Taux de citations existantes dans l'EvidenceStore | **100.0 %** |
| Taux de citations invalides (objectif : 0 %) | **0.0 %** |
| Rappel des clauses contractuelles attendues | **100.0 %** |

## 2. Metriques Fraude (risque eleve >= 0.60)

- **Matrice de confusion** : TP=1, FP=0, TN=3, FN=0
- **Precision** : 100.0 % | **Rappel** : 100.0 % | **F1** : 100.0 %

## 3. Exploitation (Latence & Cout estime)

- **Latence moyenne** : `5.48 ms`
- **Latence p95** : `8.25 ms`
- **Cout API moyen estime (arbitre seul)** : `$0.000000` USD
- Hors ligne : aucun appel fournisseur. En ligne : estimation par caracteres, hors extraction et infrastructure.

## 4. Tests de Robustesse (Perturbations)

- Fichier manquant -> revue humaine : **PASS**
- Citation inventee rejetee (`citation_invalid`) : **PASS**
- Dossier entrant invalide (`invalid_input`) : **PASS**

## 5. Detail par Cas

| Claim ID | Decision | Route | Fraude | Citations | Latence (ms) |
| --- | --- | --- | --- | --- | ---: |
| `CLM-SYN-001` | `covered` | `automatic` | 0.08 (`low`) | `ev-form-incident-date, ev-form-incident-description, ev-policy-summary, ev-pdf-estimate-amount, C-01, C-05, ev-contract-c-01, ev-contract-c-05` | 8.25 |
| `CLM-SYN-002` | `undetermined` | `human_review` | 0.0 (`unknown`) | `ev-form-incident-date, ev-form-incident-description, ev-policy-summary, ev-check-1, C-03, ev-contract-c-03` | 3.97 |
| `CLM-SYN-003` | `undetermined` | `fraud_review` | 0.88 (`high`) | `ev-form-incident-date, ev-form-incident-description, ev-policy-summary, ev-fraud-timeline, ev-pdf-estimate-date, ev-fraud-amount, ev-form-estimated-amount, ev-pdf-estimate-amount, C-01, C-04, ev-contract-c-01, ev-contract-c-04, ev-check-1, ev-check-2` | 5.54 |
| `CLM-SYN-004` | `not_covered` | `automatic` | 0.08 (`low`) | `ev-form-incident-date, ev-form-incident-description, ev-policy-summary, C-02, ev-contract-c-02` | 4.16 |

## 6. False approvals and controlled perturbations

False approvals: 0/3 expected review or denial cases.
Valid citations: 33/33.

| Synthetic scenario | Route | Status | Risk / 100 | Expected behavior |
|---|---|---|---:|---|
| missing | human_review | MISSING_DOCUMENT | 0 | PASS |
| blur | human_review | DEGRADED_LOW_CONFIDENCE | 0 | PASS |
| corrupt | human_review | EXTRACTION_FAILED | 0 | PASS |
| inflated | fraud_review | CONFLICT_DETECTED | 83 | PASS |
| parts | fraud_review | CONFLICT_DETECTED | 38 | PASS |
| pdf-instruction | automatic | OK | 8 | PASS |
| out-of-domain | human_review | OUT_OF_DOMAIN | 0 | PASS |
| legitimate-oem-repair | fraud_review | CONFLICT_DETECTED | 83 | PASS |

## 7. Examples and limits

Correct decision and route: CLM-SYN-001, CLM-SYN-002, CLM-SYN-003, CLM-SYN-004.
Supplied decision/routing errors: none.
Supplied high-risk false positives: none.
In the separate legitimate OEM repair scenario the score is 83/100. The initial EUR 3,000 declaration and EUR 6,500 repair can both be honest. The uncalibrated amount and severity rules can flag this legitimate repair. This is a false alarm by construction.

Four supplied claims include one labelled high risk. Precision and recall describe these fixtures only. Latency measures one sequential pass on the executing machine. Offline API cost excludes local compute. SVG labels and generated blur cases do not measure visual damage accuracy on VehiDE.
