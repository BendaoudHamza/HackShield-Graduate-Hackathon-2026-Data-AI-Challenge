# Resultats de l'evaluation VeriClaim

Genere le 2026-12-09 13:59:00 UTC par `python scripts/evaluate.py`.

## Metriques

| Metrique | official-dev | team-holdout | overall |
|---|---|---|---|
| Exactitude de la decision (%) | 100 | 100 | 100 |
| Exactitude de la route (%) | 100 | 100 | 100 |
| Exactitude du niveau de fraude (%) | 75 | 77.8 | 76.9 |
| Exactitude du montant eligible (%) | n/a | 100 | 100 |
| Taux de revue humaine (%) | 50 | 66.7 | 61.5 |
| Precision de la mise en revue (%) | 100 | 100 | 100 |
| Rappel de la mise en revue (%) | 100 | 100 | 100 |
| Citations requises retrouvees (%) | 100 | 87.5 | 92.9 |
| Decisions avec citation invalide (%) | 0 | 0 | 0 |
| Precision fraude (high) | 0.5 | n/a | 0.5 |
| Rappel fraude (high) | 1 | 0 | 0.5 |
| F1 fraude (high) | 0.667 | n/a | 0.5 |
| Latence moyenne (ms) | 26.65 | 21.1 | 22.81 |
| Latence p95 (ms) | 42.43 | 24.44 | 42.43 |
| Cout par dossier (EUR) | 0 | 0 | 0 |
| Dossiers | 4 | 9 | 13 |

## Matrice de confusion fraude (positif = high)

| Split | VP | FP | FN | VN |
|---|---|---|---|---|
| official-dev | 1 | 1 | 0 | 2 |
| team-holdout | 0 | 0 | 1 | 8 |
| overall | 1 | 1 | 1 | 10 |

## Detail par dossier

Une cellule en gras indique un ecart : `attendu -> obtenu`.

| Split | Dossier | Decision | Route | Fraude | Montant eligible | Citations requises | Citation invalide |
|---|---|---|---|---|---|---|---|
| official-dev | CLM-SYN-001 | covered | automatic | low | 1550 | C-01, C-05 | non |
| official-dev | CLM-SYN-002 | undetermined | human_review | unknown | - | C-03 | non |
| official-dev | CLM-SYN-003 | undetermined | fraud_review | high | - | C-01, C-04 | non |
| official-dev | CLM-SYN-004 | not_covered | automatic | **low -> high** | - | C-02 | non |
| team-holdout | HO-001 | covered | automatic | low | 1900 | C-01, C-05 | non |
| team-holdout | HO-002 | undetermined | human_review | **medium -> low** | - | **manque C-01** | non |
| team-holdout | HO-003 | not_covered | automatic | low | - | C-01 | non |
| team-holdout | HO-004 | not_covered | automatic | low | - | C-01 | non |
| team-holdout | HO-005 | undetermined | human_review | unknown | - | C-03 | non |
| team-holdout | HO-006 | undetermined | human_review | unknown | - | C-03 | non |
| team-holdout | HO-007 | undetermined | human_review | unknown | - | - | non |
| team-holdout | HO-008 | undetermined | fraud_review | **high -> medium** | - | C-04 | non |
| team-holdout | HO-009 | undetermined | human_review | unknown | - | - | non |

## Notes des dossiers

- **HO-001** : Collision couverte, devis coherent de 2400 EUR, franchise de 500 EUR : 1900 EUR pris en charge.
- **HO-002** : Choc avant declare mais l'image du pare-chocs avant est intacte alors que le devis s'eleve a 4200 EUR : dommage non coherent avec l'evenement, verification humaine.
- **HO-003** : La police POL-SYN-AUTO-004 ne couvre que la responsabilite civile : pas de garantie dommages collision.
- **HO-004** : Sinistre du 2026-05-15, avant le debut de la police POL-SYN-AUTO-003 (2026-06-01).
- **HO-005** : Devis illisible, aucun montant extrait : extraction_failed, revue humaine sans presumer de fraude.
- **HO-006** : Photo des dommages introuvable : piece manquante, revue humaine sans presumer de fraude.
- **HO-007** : Date du sinistre invalide (2026-13-45) : invalid_input, revue humaine.
- **HO-008** : Montant declare de 7900 EUR contre un devis de 2400 EUR et recit vague (nuit, sans temoin) : revue fraude, sans refus automatique.
- **HO-009** : Police POL-SYN-AUTO-999 inconnue : invalid_input, revue humaine.
