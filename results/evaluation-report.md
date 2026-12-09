# VeriClaim - Rapport d'Evaluation

- **Date (UTC)** : `2026-12-09T10:19:48.123953+00:00`
- **Mode** : `gemini` (`gemini-2.5-flash`)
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

- **Latence moyenne** : `4610.98 ms`
- **Latence p95** : `6304.7 ms`
- **Cout moyen estime par dossier** : `$0.000484` USD

## 4. Tests de Robustesse (Perturbations)

- Fichier manquant -> revue humaine : **PASS**
- Citation inventee rejetee (`citation_invalid`) : **PASS**
- Dossier entrant invalide (`invalid_input`) : **PASS**

## 5. Detail par Cas

| Claim ID | Decision | Route | Fraude | Citations | Latence (ms) |
| --- | --- | --- | --- | --- | ---: |
| `CLM-SYN-001` | `covered` | `automatic` | 0.08 (`low`) | `ev-form-incident-date, ev-pdf-estimate-amount, ev-policy-summary, C-01, C-05` | 6304.7 |
| `CLM-SYN-002` | `undetermined` | `human_review` | 0.0 (`unknown`) | `ev-contract-c-03, C-03` | 4304.69 |
| `CLM-SYN-003` | `undetermined` | `fraud_review` | 0.88 (`high`) | `ev-form-incident-date, ev-pdf-estimate-date, ev-form-estimated-amount, ev-pdf-estimate-amount, C-01, C-04` | 4201.35 |
| `CLM-SYN-004` | `not_covered` | `automatic` | 0.08 (`low`) | `ev-form-incident-description, ev-contract-c-02, C-02` | 3633.16 |
