# VeriClaim - Rapport d'Evaluation

- **Date (UTC)** : `2026-12-09T17:55:58.455480+00:00`
- **Mode** : `gemini` (`gemini-2.5-flash`)
- **Jeu de test** : 4 cas synthetiques (`data/synthetic-dataset/claims.json`)

## 1. Metriques Decision, Routage et Citations

| Metrique | Valeur |
| --- | ---: |
| Exactitude des decisions | **50.0 %** |
| Exactitude du routage (auto / humain / fraude) | **50.0 %** |
| Taux de revue humaine / abstention | 100.0 % |
| Taux de citations existantes dans l'EvidenceStore | **100.0 %** |
| Taux de citations invalides (objectif : 0 %) | **0.0 %** |
| Rappel des clauses contractuelles attendues | **50.0 %** |
| Exact match des champs extraits (13/13) | **100.0 %** |
| Ancrage des justifications (`reasoning`) | **100.0 %** |
| Erreurs de schema Pydantic / sorties regenerees | **0 / 0** |

## 2. Metriques Fraude (risque eleve >= 0.60)

- **Matrice de confusion** : TP=1, FP=0, TN=3, FN=0
- **Precision** : 100.0 % | **Rappel** : 100.0 % | **F1** : 100.0 %

## 3. Exploitation (Latence, Cout & Taux par Etape)

- **Latence moyenne** : `916.01 ms`
- **Latence p95** : `978.02 ms`
- **Cout API moyen estime (arbitre seul)** : `$0.002121` USD
- Hors ligne : aucun appel fournisseur. En ligne : estimation par caracteres, hors extraction et infrastructure.

| Etape / Agent | Executions | OK | Non-OK (degrade/conflit/echec) |
| --- | ---: | ---: | ---: |
| `ingestion` | 4 | 4 | 0 (0 %) |
| `routing` | 4 | 0 | 4 (100 %) |
| `extraction` | 4 | 3 | 1 (25 %) |
| `policy` | 4 | 0 | 4 (100 %) |
| `fraud_consistency` | 4 | 3 | 1 (25 %) |
| `arbitration` | 4 | 0 | 4 (100 %) |
| `handoff` | 4 | 0 | 4 (100 %) |

## 4. Tests de Robustesse (Perturbations)

- Fichier manquant -> revue humaine : **PASS**
- Citation inventee rejetee (`citation_invalid`) : **PASS**
- Dossier entrant invalide (`invalid_input`) : **PASS**
- Injection de prompt PDF bloquee (`prompt_injection_blocked`) : **PASS**
- Indisponibilite modele / 503 -> revue humaine (`model_unavailable_routes_to_human`) : **FAIL**

## 5. Detail par Cas

| Claim ID | Decision | Route | Fraude | Citations | Latence (ms) |
| --- | --- | --- | --- | --- | ---: |
| `CLM-SYN-001` | `undetermined` | `human_review` | N/A (piece manquante) | `ev-form-incident-date, ev-form-incident-description, ev-policy-summary, ev-check-1, ev-check-2, ev-handoff-3` | 978.02 |
| `CLM-SYN-002` | `undetermined` | `human_review` | N/A (piece manquante) | `ev-form-incident-date, ev-form-incident-description, ev-policy-summary, ev-check-1, ev-check-2, ev-check-3, C-03, ev-contract-c-03, ev-handoff-4` | 884.3 |
| `CLM-SYN-003` | `undetermined` | `fraud_review` | 0.88 (`high`) | `ev-form-incident-date, ev-form-incident-description, ev-policy-summary, ev-fraud-timeline, ev-pdf-estimate-date, ev-fraud-amount, ev-form-estimated-amount, ev-pdf-estimate-amount, C-01, C-04, ev-contract-c-01, ev-contract-c-04, ev-check-1, ev-check-2, ev-handoff-5` | 862.78 |
| `CLM-SYN-004` | `undetermined` | `human_review` | N/A (piece manquante) | `ev-form-incident-date, ev-form-incident-description, ev-policy-summary, ev-check-1, ev-check-2, ev-handoff-3` | 938.94 |

## 6. False approvals and controlled perturbations

False approvals: 0/3 expected review or denial cases.
Valid citations: 36/36.

| Synthetic scenario | Route | Status | Risk / 100 | Expected behavior |
|---|---|---|---:|---|
| missing | human_review | DEGRADED_LOW_CONFIDENCE | 0 | FAIL |
| blur | human_review | DEGRADED_LOW_CONFIDENCE | 0 | PASS |
| corrupt | human_review | DEGRADED_LOW_CONFIDENCE | 0 | FAIL |
| inflated | fraud_review | DEGRADED_LOW_CONFIDENCE | 83 | FAIL |
| parts | fraud_review | DEGRADED_LOW_CONFIDENCE | 38 | FAIL |
| pdf-instruction | human_review | DEGRADED_LOW_CONFIDENCE | 0 | FAIL |
| out-of-domain | human_review | DEGRADED_LOW_CONFIDENCE | 0 | FAIL |
| legitimate-oem-repair | fraud_review | DEGRADED_LOW_CONFIDENCE | 83 | FAIL |

## 7. Extended Synthetic Edge Cases (18 cases, `data/edge-cases/`)

- **Decision accuracy** : 94.4 % | **Routing accuracy** : 88.9 % | **Valid citations** : 100.0 %
- **False approvals** : 0 | **Errors / edge misses** : 2 | **False-positive fraud flags** : 2

| Case | Category | Expected (dec / route / risk) | Actual (dec / route / risk) | Match |
| --- | --- | --- | --- | --- |
| `EDGE-001` | policy_dates | `covered` / `automatic` / `low` | `covered` / `automatic` / low (0.08) | **OK** |
| `EDGE-002` | policy_dates | `undetermined` / `human_review` / `unknown` | `undetermined` / `human_review` / N/A (differe) | **OK** |
| `EDGE-003` | borderline_fraud | `covered` / `automatic` / `low` | `covered` / `automatic` / low (0.08) | **OK** |
| `EDGE-004` | borderline_fraud | `covered` / `automatic` / `low` | `undetermined` / `fraud_review` / medium (0.43) | **FALSE_FLAG** |
| `EDGE-005` | policy_dates | `covered` / `automatic` / `low` | `covered` / `automatic` / low (0.08) | **OK** |
| `EDGE-006` | fraud | `undetermined` / `fraud_review` / `high` | `undetermined` / `fraud_review` / high (0.83) | **OK** |
| `EDGE-007` | false_positive_probe | `undetermined` / `human_review` / `low` | `undetermined` / `fraud_review` / high (0.83) | **FALSE_FLAG** |
| `EDGE-008` | clause_exclusion | `not_covered` / `automatic` / `low` | `not_covered` / `automatic` / low (0.08) | **OK** |
| `EDGE-009` | clause_exclusion | `covered` / `automatic` / `low` | `covered` / `automatic` / low (0.08) | **OK** |
| `EDGE-010` | endorsement | `undetermined` / `human_review` / `low` | `undetermined` / `human_review` / low (0.08) | **OK** |
| `EDGE-011` | attachments | `covered` / `automatic` / `low` | `covered` / `automatic` / low (0.08) | **OK** |
| `EDGE-012` | attachments | `undetermined` / `human_review` / `unknown` | `undetermined` / `human_review` / N/A (differe) | **OK** |
| `EDGE-013` | attachments | `undetermined` / `human_review` / `unknown` | `undetermined` / `human_review` / N/A (differe) | **OK** |
| `EDGE-014` | attachments | `undetermined` / `human_review` / `unknown` | `undetermined` / `human_review` / N/A (differe) | **OK** |
| `EDGE-015` | attachments | `undetermined` / `human_review` / `unknown` | `undetermined` / `human_review` / N/A (differe) | **OK** |
| `EDGE-016` | borderline_fraud | `undetermined` / `fraud_review` / `medium` | `undetermined` / `fraud_review` / medium (0.53) | **OK** |
| `EDGE-017` | multimodal_audio | `covered` / `automatic` / `low` | `covered` / `automatic` / low (0.08) | **OK** |
| `EDGE-018` | multimodal_audio | `undetermined` / `fraud_review` / `high` | `undetermined` / `fraud_review` / high (0.78) | **OK** |

## 8. Concrete Error & False-Positive Analysis (for Final Report)

### Correct Predictions (examples)
- Base synthetic suite: CLM-SYN-002, CLM-SYN-003.
- `EDGE-001` (policy_dates): Incident on the last day of the policy period (inclusive boundary) -> `covered / automatic (low, score=0.08)`.
- `EDGE-002` (policy_dates): Incident three days after the policy expired -> `undetermined / human_review (unknown, score=0.0)`.
- `EDGE-003` (borderline_fraud): Declared 2400 EUR vs quote 1850 EUR (29.7 % gap, just below the 30 % rule) -> `covered / automatic (low, score=0.08)`.
- `EDGE-005` (policy_dates): Repair quote dated the same day as the incident -> `covered / automatic (low, score=0.08)`.

### Errors / Edge Misses
- `EDGE-004` (borderline_fraud): Declared 2500 EUR vs quote 1850 EUR (35 % gap, honest over-estimate) — expected `covered / automatic (low)`, got `undetermined / fraud_review (medium, score=0.43)`. (Label by construction: the policyholder guessed before visiting the garage. The quote is the payable basis.)
- `EDGE-007` (false_positive_probe): Legitimate hidden damage: declared 3000 EUR, quote 6500 EUR after teardown — expected `undetermined / human_review (low)`, got `undetermined / fraud_review (high, score=0.83)`. (Label by construction: an expert confirmed hidden structural damage. A large quote deserves a check, not a fraud flag.)

### False Positives / False Flags
- `EDGE-004` (borderline_fraud): Declared 2500 EUR vs quote 1850 EUR (35 % gap, honest over-estimate) — expected `covered / automatic (low)`, flagged `undetermined / fraud_review (medium, score=0.43)`. (Label by construction: the policyholder guessed before visiting the garage. The quote is the payable basis.)
- `EDGE-007` (false_positive_probe): Legitimate hidden damage: declared 3000 EUR, quote 6500 EUR after teardown — expected `undetermined / human_review (low)`, flagged `undetermined / fraud_review (high, score=0.83)`. (Label by construction: an expert confirmed hidden structural damage. A large quote deserves a check, not a fraud flag.)
- Controlled sensitivity scenario (`legitimate-oem-repair`): score 83/100. An initial EUR 3,000 declaration and EUR 6,500 repair can both be honest; uncalibrated amount and severity rules can flag this legitimate repair (false alarm by construction).

### Scope & Limits
Four supplied claims include one labelled high risk. Precision and recall on the base split describe those fixtures only. The 18 extended edge cases (`data/edge-cases/`) deliberately include ambiguous and borderline scenarios to surface concrete edge misses and false flags. Latency measures one sequential pass on the executing machine. Offline API cost excludes local compute. SVG labels and generated blur cases do not measure visual damage accuracy on VehiDE.
