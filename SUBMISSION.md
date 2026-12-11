# Checklist de rendu

## A remettre

- [x] depot lisible avec instructions d'installation ; -> `README.md` (Installation, Lancer)
- [x] prototype executable sur au moins un dossier complet ; -> `python -m vericlaim` (4 cas), `python -m vericlaim.portal`
- [x] schema ou contrat de l'EvidenceStore ; -> `contracts/evidence-store.schema.json`, `vericlaim/schemas.py`
- [x] au moins une decision avec citations verifiables ; -> `results/example-decision.json`, portail `/claims/CLM-SYN-001`
- [x] score de fraude et explication des signaux ; -> `vericlaim/agents/checks.py`, portail `/claims/CLM-SYN-003`, `notebooks/01_fraud_eda_model.ipynb`
- [x] cas d'erreur ou de revue humaine ; -> CLM-SYN-002, CLM-SYN-003, 39 perturbations (`evaluation/perturbations.py`)
- [x] evaluation avec protocole et chiffres ; -> `README.md` (Evaluation), `results/metrics.json`, `results/holdout_report.json`, `results/heldout/`, portail `/dashboard`
- [x] limites, cout, latence et risques ; -> `README.md` (Limites connues), portail `/dashboard` (sections 4 et 6)
- [x] presentation de 5 a 8 minutes ; -> `report/presentation.pdf` (11 diapositives, regeneree par `python report/make_slides.py`) ; rapport : `report/rapport-vericlaim.pdf`
- [x] aucune donnee personnelle ni secret dans le depot. -> verifie le 11/12 (aucune cle, aucun jeton, datasets externes exclus par `.gitignore`)

## Format de demonstration

1. Presenter le dossier entrant.
2. Montrer les sorties des specialistes.
3. Montrer l'EvidenceStore et les identifiants de preuves.
4. Afficher la decision, les citations et le score de fraude.
5. Executer un cas degrade et expliquer le comportement attendu.

## Questions de soutenance

- Quelle partie est deterministe et quelle partie est probabiliste ?
- Comment empechez-vous l'arbitre d'utiliser une piece brute ?
- Comment detectez-vous une citation inventee ?
- Quels cas doivent obligatoirement etre transmis a un humain ?
- Qu'avez-vous mesure, et quelles erreurs restent non mesurees ?