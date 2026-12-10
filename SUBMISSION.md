# Checklist de rendu

## A remettre

- [x] depot lisible avec instructions d'installation ; → `README.md` (Quick start)
- [x] prototype executable sur au moins un dossier complet ; → `python -m vericlaim.demo`
- [x] schema ou contrat de l'EvidenceStore ; → `contracts/evidence-store.schema.json`, `vericlaim/models.py`
- [x] au moins une decision avec citations verifiables ; → `results/example-decision.json`, validateur dans `vericlaim/arbiter.py`
- [x] score de fraude et explication des signaux ; → `vericlaim/fraud.py`, README (Fraud signals)
- [x] cas d'erreur ou de revue humaine ; → cas degrade de la demo, portail `streamlit run app/portal.py`
- [x] evaluation avec protocole et chiffres ; → `results/metrics.md`, `results/perturbations-test-split.md`, `docs/image-model.md`
- [x] limites, cout, latence et risques ; → README (Results, Limits)
- [ ] presentation de 5 a 8 minutes ;
- [x] aucune donnee personnelle ni secret dans le depot. → donnees synthetiques, photos VehiDE non commitees, `.env` ignore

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