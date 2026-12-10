# Résultats de l'évaluation

Tous les fichiers de ce dossier sont générés par :

```bash
python scripts/evaluate.py
```

Le script traite les 4 dossiers de `data/synthetic-dataset` (jeu `official-dev`) et les 9 dossiers de `data/team-holdout` (jeu `team-holdout`), avec les polices de `data/synthetic-dataset/policies.json`. Il compare chaque décision au fichier `expected-results.json` du jeu, puis réécrit les fichiers ci-dessous. Une nouvelle exécution remplace les fichiers existants ; seules les latences et la date de génération changent d'une exécution à l'autre.

| Fichier ou dossier | Contenu |
|---|---|
| `decisions/<claim_id>.json` | Décision de chaque dossier (13 fichiers) : décision, route, score et signaux de fraude, montant éligible, citations, confiance, explication, projet de lettre, erreurs, latence |
| `evidence/<claim_id>.json` | EvidenceStore complet de chaque dossier : preuves, fraude, cohérence, erreurs et statut de chaque agent |
| `metrics.json` | Métriques par jeu (`splits`), métriques globales (`overall`) et détail attendu / obtenu de chaque dossier (`cases`) |
| `RESULTS.md` | Les mêmes résultats sous forme de tableaux lisibles ; les écarts avec les attendus sont en gras (`attendu -> obtenu`) |
| `example-decision.json` | Copie de la décision de `CLM-SYN-001`, exemple de sortie demandé par le kit |

Métriques calculées dans `metrics.json` : exactitude de la décision, de la route, du niveau de fraude et du montant éligible ; taux de revue humaine ; précision et rappel de la mise en revue ; part des citations requises retrouvées ; part des décisions avec une citation invalide ; matrice de confusion, précision, rappel et F1 de la détection de fraude (classe positive : `high`) ; latence moyenne et p95 ; coût par dossier.

Chaque fichier de `evidence/` respecte le contrat [contracts/evidence-store.schema.json](../contracts/evidence-store.schema.json) : l'orchestrateur valide l'EvidenceStore avec ce schéma avant de le transmettre à l'arbitre, et `tests/test_synthetic_cases.py` le vérifie pour les 4 cas officiels.

Les résultats du modèle de détection des dommages (YOLO sur VehiDE) ne sont pas ici : ils sont dans [training/README.md](../training/README.md) et `training/results/`.
