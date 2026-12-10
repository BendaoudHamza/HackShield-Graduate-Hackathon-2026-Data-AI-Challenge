# Checklist de rendu

## A remettre

- [x] depot lisible avec instructions d'installation ;
  -> README.md, section « Démarrage rapide (5 minutes) »
- [x] prototype executable sur au moins un dossier complet ;
  -> `python -m vericlaim data/synthetic-dataset/claims.json` ; `python scripts/demo.py`
- [x] schema ou contrat de l'EvidenceStore ;
  -> contracts/evidence-store.schema.json, vérifié par `validate_store_schema` dans vericlaim/pipeline.py
- [x] au moins une decision avec citations verifiables ;
  -> results/example-decision.json ; contrôle `validate_citations` dans vericlaim/arbiter.py, testé par tests/test_guards.py
- [x] score de fraude et explication des signaux ;
  -> vericlaim/fraud.py ; README.md, section « Score de fraude » ; `fraud_signals` dans results/decisions/CLM-SYN-003.json
- [x] cas d'erreur ou de revue humaine ;
  -> tests/test_guards.py ; `python scripts/demo.py --claim-id CLM-SYN-001 --degrade` ; dossiers HO-005 à HO-009 de data/team-holdout
- [x] evaluation avec protocole et chiffres ;
  -> `python scripts/evaluate.py` ; results/RESULTS.md, results/metrics.json ; training/README.md pour le modèle image
- [x] limites, cout, latence et risques ;
  -> README.md, sections « Limites connues » et « Tests et évaluation » (latence moyenne et p95, coût par dossier)
- [ ] presentation de 5 a 8 minutes ;
- [ ] aucune donnee personnelle ni secret dans le depot.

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