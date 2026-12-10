# Checklist de rendu

## Équipe et remise

- **Équipe :** shegpt
- **Membres :** Iman Iqor, Ismail Chakankar
- **Fork :** [github.com/iman-iqor/shegpt](https://github.com/iman-iqor/shegpt), fork de `BendaoudHamza/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge`
- **Branche de remise :** `BRANCH_shegpt`

Selon la dernière consigne des organisateurs, l’équipe publie les livrables sur la branche `BRANCH_<Nom-de-l-équipe>` de son fork, avant le 11 décembre à minuit. Cette consigne remplace la procédure de dépôt central de `COLLABORATION.md`.

Les livrables comprennent le [README](README.md), les [résultats des quatre cas synthétiques](results/per-claim-synthetic-dataset.json), les [mesures sur le jeu de test](results/metrics.md), le [rapport PDF](docs/rapport-vericlaim.pdf), sa [version anglaise détaillée](docs/report-en.pdf) et les [diapositives de la présentation](docs/presentation.pdf).

## A remettre

- [x] depot lisible avec instructions d'installation ; → `README.md` (Quick start)
- [x] prototype executable sur au moins un dossier complet ; → `python -m vericlaim.demo`
- [x] schema ou contrat de l'EvidenceStore ; → `contracts/evidence-store.schema.json`, `vericlaim/models.py`
- [x] au moins une decision avec citations verifiables ; → `results/example-decision.json`, validateur dans `vericlaim/arbiter.py`
- [x] score de fraude et explication des signaux ; → `vericlaim/fraud.py`, README (Fraud signals)
- [x] cas d'erreur ou de revue humaine ; → cas degrade de la demo, portail `streamlit run app/portal.py`
- [x] evaluation avec protocole et chiffres ; → `results/metrics.md`, `results/perturbations-test-split.md`, `docs/image-model.md`
- [x] limites, cout, latence et risques ; → README (Results, Limits)
- [x] presentation de 5 a 8 minutes ; → [`docs/presentation.pdf`](docs/presentation.pdf) : 14 diapositives (environ 7 min 50 s, Iman Iqor puis Ismail Chakankar) et 3 diapositives de réserve pour les questions
- [x] Aucune donnée personnelle ni aucun secret dans le dépôt. Les métadonnées de la fiche Word d’origine nomment son auteur, l’organisateur : ce fichier vient du kit fourni (commit `1867c64`) et ne contient aucune donnée de l’équipe.

## Vérification avant remise

Sur une copie neuve de la branche `BRANCH_shegpt` au commit `a0c497e`, avec Python 3.12 et PyTorch sur CPU, 96 tests ont réussi. Un test a été ignoré car les photos VehiDE ne sont pas livrées. La démonstration a produit une prise en charge automatique de 1 550 EUR, une revue fraude puis une revue humaine après suppression du devis.

Le contrôle des 111 fichiers suivis, métadonnées des deux rapports PDF comprises, n’a détecté ni clé secrète, ni fichier `.env`, ni adresse électronique, ni photo JPEG, ni numéro de plaque. Le modèle `.env.example` est vide de toute valeur. La fiche Word vient du kit des organisateurs : ses métadonnées ne nomment que son auteur.

## Couverture de [RESULTS_EXPECTATIONS.md](RESULTS_EXPECTATIONS.md)

| Point vérifié | Résultat et justificatif |
| --- | --- |
| Sortie et cas obligatoires | [Décision complète](results/example-decision.json) et [quatre cas publics](results/per-claim-synthetic-dataset.json). Le cas 002 attend le devis, le 003 déclenche une vérification sans accusation et le 004 cite C-02. |
| Décision et routage | Sur les 16 dossiers de test, le modèle local reproduit les 16 décisions et les 16 orientations attendues. Les [métriques](results/metrics.json) donnent la précision par route, les abstentions et les revues. Les 7 dossiers ambigus ou à risque ont tous été orientés vers une revue. |
| Citations | Les 87 références du [jeu de test](results/per-claim-test-split.json) et les 20 des cas publics correspondent à des identifiants de preuve du même dossier, en reliant chaque clause à sa preuve contractuelle. Aucun dossier sans preuve citée. |
| Fraude | Le [rapport](results/metrics.md) et les [données détaillées](results/metrics.json) donnent la précision, le rappel, le F1, la matrice de confusion, les distributions et les seuils. Au seuil de 0,5, aucun faux positif ni faux négatif parmi les 13 dossiers étiquetés, donc aucun exemple observé à présenter. |
| Extraction et exploitation | Le [rapport](results/metrics.md) donne la concordance des montants éligibles, la latence moyenne et p95, le coût et le taux d’échec global. Le [bilan image](results/vision-test.json) mesure la classification des dommages. Les [perturbations](results/perturbations-test-split.md) couvrent les pièces absentes ou illisibles. Le [README](README.md) décrit le repli sur des réponses simulées sans PyTorch. |
| Limites et code à montrer | Les 16 dossiers synthétiques ont été tenus à l’écart du réglage, mais conçus par la même équipe. Le [README](README.md#how-it-works) décrit le schéma, l’arbitre, le contrôle des citations, l’orchestration et le score de fraude. Les [tests du pipeline](tests/test_orchestrator.py) couvrent les quatre cas, les perturbations et le rejet des citations inventées. |

### Mesures manquantes

- Exactitude par champ extrait du formulaire et du devis, notamment la date, la zone et le montant brut. Le montant éligible est calculé après franchise.
- Part des citations qui justifient réellement la conclusion. La présence des identifiants ne suffit pas à mesurer ce point.
- Nombre d’erreurs de schéma et de sorties régénérées : nul par construction (sorties Pydantic, aucun LLM dans le chemin par défaut), mais sans compteur dédié.
- Taux d’échec par agent rapporté à ses appels. Le bilan des perturbations fournit des nombres d’erreurs par étape.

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
