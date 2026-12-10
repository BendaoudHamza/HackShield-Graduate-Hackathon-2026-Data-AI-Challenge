# Plan de travail - équipe Netro (niveau avancé)

Rendu : branche `BRANCH_Netro`, **11 décembre 2026 à minuit** (objectif : tout poussé à **22 h**).
Contrôle : chaque tâche renvoie aux cases de `REFERENTIEL.md` (F = fonctions, N = règles, A = niveau avancé).
**Personne A** = ayach (vision). **Personne B** = coéquipier (fraude / données tabulaires).

---

## ✅ Fait (mercredi 9)

| Tâche | Livrable | Réf. |
| --- | --- | --- |
| Structure, environnement, référentiel | `vericlaim/`, `requirements.txt`, `REFERENTIEL.md` | R2-R5, N5 |
| EDA VehiDE | `notebooks/02_vehide_eda.ipynb`, `results/vision/eda/` | F8 |
| Nettoyage + conversion YOLO, split train/val/test | `vericlaim/vision/convert_vehide.py` | F7, F8 |
| Entraînement YOLOv8n-seg (Kaggle) + évaluation test | `models/vehide_yolov8n_seg_best.pt`, `results/vision/test_metrics.json` | F2, F8 |
| Agent images (qualité, détection, SVG, états d'erreur) | `vericlaim/agents/image_agent.py` + 10 tests | F2, F7 |

---

## Jeudi 10 - matin (9 h - 13 h) : les agents et la fraude

| # | Tâche | Qui | Livrable | Réf. | Terminé quand |
| --- | --- | --- | --- | --- | --- |
| 1 | Validation du dossier (pièces, formats, police active) | Claude | `agents/intake.py` | F1, F7 | dossier incomplet → `invalid_input` |
| 2 | Agent formulaire (date, type, montant, police) | Claude | `agents/form_agent.py` | F2, F3 | preuves `ev-form-*` |
| 3 | Agent devis (montant, date, zone ; .txt et .pdf) | Claude | `agents/document_agent.py` | F2, F3 | preuves `ev-pdf-*`, `extraction_failed` si illisible |
| 4 | Contrat : découpage par clause + BM25 + petit modèle dense + validateur | Claude | `agents/contract_agent.py` | F4 | C-01..C-05 retrouvées et citées |
| 5 | Modèle de fraude sur `fraud_oracle.csv` (nettoyage, boosting, F1, matrice de confusion, importance des variables) | B (Claude prépare le notebook) | `notebooks/01_fraud_eda_model.ipynb`, `results/fraud/` | F5, F8 | métriques sur un test séparé |
| 6 | Mesures de l'agent images sur le test (précision par image, latence CPU, JPEG tronqués) | A | `evaluation/eval_vision.py`, `results/vision/agent_metrics.json` | F8 | chiffres dans `results/` |

## Jeudi 10 - après-midi (14 h - 19 h) : la décision de bout en bout

| # | Tâche | Qui | Livrable | Réf. | Terminé quand |
| --- | --- | --- | --- | --- | --- |
| 7 | Agrégateur de fraude (signaux explicables liés aux preuves) + auditeur de cohérence | Claude | `fraud_agent.py`, `consistency_agent.py` | F5, A1, N7 | contradictions du cas 003 détectées |
| 8 | Arbitre aveugle (règles, lit seulement l'EvidenceStore) | Claude | `agents/arbiter.py` | F6, N2 | décision + route + citations |
| 9 | Validateur de citations (rejet + régénération + journal) | Claude | `validators/citations.py` | N3, N4 | citation inventée → `citation_invalid` |
| 10 | Lettre de sortie | Claude | `agents/letter_writer.py` | F10 | projet de lettre par dossier |
| 11 | Orchestrateur parallèle (agents en parallèle, états d'erreur, latence par étape) | Claude | `orchestrator.py`, `python -m vericlaim` | N6, A2 | les 4 cas tournent de bout en bout |
| 12 | Tests des 4 cas + test arbitre aveugle + perturbations | A + B | `tests/test_synthetic_cases.py`, `tests/test_perturbations.py` | §4, A3 | 4/4 conformes, perturbations gérées |

## Jeudi 10 - soir (20 h - 23 h) : évaluation, portail, tableau de bord

| # | Tâche | Qui | Livrable | Réf. | Terminé quand |
| --- | --- | --- | --- | --- | --- |
| 13 | Jeu de test séparé (perturbations générées, graine fixe) + métriques globales | Claude | `evaluation/`, `results/metrics.json`, `results/example-decision.json` | §5, §6 | exactitude, citations 100 %, latence p95, coût |
| 14 | Portail de revue humaine (FastAPI + page HTML) | Claude | `vericlaim/portal/` | A4 | voir preuves/décision/score, valider ou corriger |
| 15 | Tableau de bord d'évaluation | Claude | page `/dashboard` du portail | A5 | métriques des 4 cas, perturbations, vision |
| 16 | Vérifier, tester en local, commit + push | A + B | - | R4 | `pytest` vert |

## Vendredi 11 : livrables et soutenance

| # | Tâche | Qui | Livrable | Réf. |
| --- | --- | --- | --- | --- |
| 17 | README de l'équipe (installation, lancement, architecture, sources et licences) | Claude + A | `README.md` | R7, F9, N8 |
| 18 | Rapport PDF (contexte, architecture, choix techniques, résultats, limites, coût, latence, risques) | Claude + A + B | `report/rapport-vericlaim.pdf` | R7, F9 |
| 19 | Présentation 5-8 min + répétition de la démo (normal, suspect, dégradé) | A + B | `report/presentation.pdf` | §9 |
| 20 | Vérification finale avec `REFERENTIEL.md`, push **avant 22 h** | A | - | §10 |

---

## Règles d'équipe

- `git pull` avant de travailler, `git add` / `commit` / `push` à la fin ; chacun ses fichiers.
- Toute modification de `vericlaim/schemas.py` est annoncée à l'autre.
- Une tâche est « terminée » seulement quand ses tests passent et qu'elle est poussée.
