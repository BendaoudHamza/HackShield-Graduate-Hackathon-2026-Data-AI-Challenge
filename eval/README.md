# Évaluation sur de nouveaux cas

```bash
python eval/build_cases.py      # génère eval/dataset/
python eval/evaluate.py         # sans LLM ; ajouter --llm avec GROQ_API_KEY
```

## Protocole
- 30 dossiers synthétiques et 5 perturbations du dossier EV-01.
- Étiquettes fixées avant exécution, d'après le contrat (C-01 à C-05) et le sujet.
- Aucun seuil ni règle modifié.
- Classe « fraude » : dossier attendu en `fraud_review`.
- Code évalué : commit 5e5428c.

## Résultats (sans LLM, 10 décembre 2026)

| Mesure | Résultat |
| --- | --- |
| Décision exacte | 31/35 |
| Route exacte | 25/35 |
| Risque exact | 23/35 |
| Montant exact (dossiers couverts) | 10/11 |
| Fraude : précision / rappel / F1 | 1,00 / 0,11 / 0,20 |
| Décisions automatiques fausses | 2 (EV-24, EV-28) |
| Décisions sans citation inexistante | 35/35 |
| Décisions sans aucune citation | 5 (toutes en revue humaine) |
| Citations requises présentes | 27/35 |

Matrices de confusion et détail par classe : `results/metrics.json`.
Prédictions par dossier : `results/predictions.json`.

## Erreurs observées
- **Fraude** : 8 cas sur 9 non envoyés en revue fraude. 6 vont en revue humaine, 2 sont acceptés automatiquement.
- **EV-22, PT-03** : devis antérieur au sinistre (score 0,25, risque faible). C-04 demande une revue fraude.
- **EV-24** : montant déclaré +80 %, accepté sans signal.
- **EV-28** : description « arrière », pièces à gauche, accepté sans signal.
- **EV-13** : police sans garantie collision, non refusée (revue humaine).
- **EV-29** : devis nommé `devis.txt`, non lu.
- **EV-17, EV-19, PT-05** : photo absente ou illisible, risque « low » au lieu de « unknown ».

## Limites
- Cas écrits par Claude (IA), qui connaissait les constantes de seuil de `fraud.py` mais n'avait pas lu les règles.
- Certaines étiquettes se discutent (EV-24, EV-25, EV-28) : à relire par l'équipe.
- Images SVG lues par leurs annotations : la vision n'est pas évaluée.
- L'arbitre LLM et la lecture des devis libres ne sont pas évalués. La latence sans LLM n'est pas représentative.
- Données synthétiques et petit échantillon : ces chiffres ne mesurent pas la performance réelle.
- Si les seuils sont corrigés d'après ces cas, ils ne sont plus un jeu de test : il en faudra de nouveaux.

## Après correction de la fraude (10 décembre 2026, sans LLM)

Une contradiction de date ou de montant suffit désormais à demander une revue fraude (poids 0,25 et 0,5 portés à 0,6).
La date du devis n'est pas comparée pour un sinistre exclu par le contrat.

| Mesure | Avant | Après |
| --- | --- | --- |
| Décision exacte | 31/35 | 31/35 |
| Route exacte | 25/35 | 29/35 |
| Risque exact | 23/35 | 27/35 |
| Fraude : précision / rappel / F1 | 1,00 / 0,11 / 0,20 | 1,00 / 0,56 / 0,71 |
| Décisions automatiques fausses | 2 | 2 (EV-24, EV-28) |

Ces 35 cas ont servi à choisir la correction : les chiffres « après » ne sont pas une mesure sur des cas nouveaux.
La section « Résultats » ci-dessus et `results/metrics_avant.json` donnent la mesure d'avant correction.
