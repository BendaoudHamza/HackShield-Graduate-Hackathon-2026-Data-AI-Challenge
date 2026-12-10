# Jeu team-holdout

Ce dossier contient 9 dossiers de sinistre fictifs écrits par l'équipe DATA_GIRLS pour tester VeriClaim au-delà des 4 cas fournis par le kit. Chaque dossier vise un comportement précis : prise en charge avec franchise, refus contractuel, pièce manquante ou illisible, entrée invalide, revue fraude.

Les dossiers suivent le format de `data/synthetic-dataset/claims.json`. Ils utilisent les polices de `data/synthetic-dataset/policies.json`, les images SVG de `data/sample-claim/` (chemins relatifs `../sample-claim/...`) et des devis texte propres à chaque dossier (`estimate-ho-00X.txt`).

## Contenu

| Fichier | Rôle |
|---|---|
| `claims.json` | Les 9 dossiers |
| `expected-results.json` | Résultat attendu de chaque dossier : `coverage_decision`, `route`, `fraud_risk`, `required_citations`, `eligible_amount_eur` si couvert, `note` |
| `estimate-ho-001.txt` à `estimate-ho-009.txt` | Devis synthétiques ; `estimate-ho-005-illisible.txt` ne contient volontairement aucun montant |

Le fichier `damage-photo-missing.svg` cité par HO-006 n'existe pas : c'est voulu.

## Dossiers

| Dossier | Scénario | Décision attendue | Route attendue | Risque de fraude attendu | Citations requises |
|---|---|---|---|---|---|
| HO-001 | Collision couverte, police POL-SYN-AUTO-002 (franchise 500 EUR), devis cohérent de 2 400 EUR | `covered`, 1 900 EUR | `automatic` | `low` | C-01, C-05 |
| HO-002 | Choc avant déclaré, mais l'image du pare-chocs avant est intacte alors que le devis s'élève à 4 200 EUR | `undetermined` | `human_review` | `medium` | C-01 |
| HO-003 | Police POL-SYN-AUTO-004, responsabilité civile seule : pas de garantie dommages collision | `not_covered` | `automatic` | `low` | C-01 |
| HO-004 | Sinistre du 2026-05-15, avant le début de la police POL-SYN-AUTO-003 (2026-06-01) | `not_covered` | `automatic` | `low` | C-01 |
| HO-005 | Devis illisible, aucun montant extrait (`extraction_failed`) | `undetermined` | `human_review` | `unknown` | C-03 |
| HO-006 | Photo des dommages introuvable | `undetermined` | `human_review` | `unknown` | C-03 |
| HO-007 | Date du sinistre invalide (2026-13-45), `invalid_input` | `undetermined` | `human_review` | `unknown` | — |
| HO-008 | Montant déclaré de 7 900 EUR contre un devis de 2 400 EUR, récit vague (« Alleged impact overnight, no witness. ») | `undetermined` | `fraud_review` | `high` | C-04 |
| HO-009 | Police POL-SYN-AUTO-999 inconnue, `invalid_input` | `undetermined` | `human_review` | `unknown` | — |

## Utilisation

Évaluation complète (avec les 4 cas officiels) :

```bash
python scripts/evaluate.py
```

Un seul dossier (ce dossier ne contient pas de `policies.json`, il faut l'indiquer) :

```bash
python -m vericlaim data/team-holdout/claims.json --policies data/synthetic-dataset/policies.json --claim-id HO-001
```

Les résultats obtenus et les écarts avec les attendus sont dans [results/RESULTS.md](../../results/RESULTS.md).

## Précision importante

Ces cas ont été écrits par l'équipe, qui connaissait les règles de décision du prototype. Ils servent de test complémentaire et de non-régression, mais ils ne remplacent pas un jeu d'évaluation indépendant, construit par des personnes qui n'ont pas vu le code. Les résultats obtenus sur ce jeu sont probablement optimistes.
