# Autoévaluation technique — 68/100

Estimation de l’équipe selon les sept critères du jury. L’évaluation porte sur la version livrée et sur les sorties conservées dans ce dossier.

| Critère | Note proposée | Justification |
|---|---:|---|
| Fonctionnement et complétude | 16/25 | Dépôt, stockage, pièces jointes, revue et suivi fonctionnent. Les cinq API métier s’enchaînent dans le banc d’essai. L’orchestration automatique depuis le portail reste à intégrer. |
| Multimodalité | 9/20 | Formulaire et devis TXT sont lus et recoupés. Le schéma transporte aussi des observations d’image. Leur origine dans ce test est une annotation synthétique. L’OCR et la détection visuelle ne sont pas évalués. |
| Fraude et décision | 11/15 | Seuil et signaux explicites, revue humaine et refus motivé. Le boosting est mesuré hors ligne. La précision de ses alertes est faible. |
| Rigueur des mesures | 10/15 | Quatre cas de conformité, perturbations, latences et test séparé pour le boosting. Le workflow global manque d’un jeu indépendant et d’une campagne de charge. |
| Traçabilité | 9/10 | Entrée structurée de l’arbitre conservée, citations contrôlées et vérification manuelle détaillée ci-dessous. La pertinence sémantique reste à mesurer sur davantage de cas. |
| Code et documentation | 9/10 | Schémas typés, tests, sources et lancement reproductible. L’adaptateur d’extraction reste spécifique aux pièces de démonstration. |
| Présentation | 4/5 | Parcours chronométré, captures réelles et décisions inspectables. La soutenance en direct reste à apprécier par le jury. |

### Résultats des quatre dossiers imposés

| Dossier | Risque des règles | Audit | Résultat local et citations |
|---|---|---|---|
| 001 · collision | Faible, 0 | Cohérent | Couvert, automatique, 1 550 €, C-01 et C-05 |
| 002 · devis manquant | Inconnu, score nul au sens JSON (`null`) | Ambigu | Indéterminé, revue humaine, C-03 |
| 003 · devis antérieur | Élevé, 0,8 | Incohérent | Indéterminé, revue fraude, C-01 et C-04 |
| 004 · panne sans collision | Faible, 0 | Cohérent | Non couvert, automatique, C-02 |

Sur le passage local, décisions et routes exactes dans **4/4** cas. Deux dossiers sur quatre vont en revue, dont un en revue spécialisée. La précision des routes prédites est de 2/2 pour l’automatique, 1/1 pour la revue ordinaire et 1/1 pour la revue fraude. Les 13 occurrences de citations dans les décisions correspondent à des preuves du dossier ou à des clauses du contrat. Aucune des quatre décisions n’est dépourvue de citation valide. Ces cas publics ont aussi servi au développement.

Sur le [premier passage Docker avec LLM](preuves/global-workflow-docker-validation.json), décisions et routes exactes dans **3/4** cas. Le quatrième dossier passe en revue humaine lorsque le modèle de l’arbitre est indisponible. La revue atteint alors 3/4. La précision est de 1/1 pour la route automatique, 1/2 pour la revue ordinaire et 1/1 pour la revue fraude. À la [relance isolée](preuves/global-workflow-docker-validation-cases-4.json), l’exclusion C-02 est correctement proposée. Sur le premier passage, l’arbitre rapporte une indisponibilité sur quatre et le rédacteur deux sur quatre, avec production d’un brouillon de secours. L’auditeur indique deux applications du LLM et deux appels sautés. Les rapports ne détaillent pas chaque tentative réseau des spécialistes.

**Temps par dossier** sur les quatre cas, de l’ingestion à la lettre, hors navigateur et démarrage. Mode local sans LLM, moyenne 15 ms, p95 empirique au rang supérieur 20 ms. Docker avec LLM, moyenne 2,62 s, p95 3,95 s au premier passage. Avec quatre mesures, ce p95 correspond au maximum. Coût API du mode local : 0 par dossier. Pour le cloud, les rapports ne conservent ni les tokens facturés ni la facture. L’estimation dépend des sommes de tokens entrants et sortants multipliées par les tarifs respectifs du modèle. Hébergement et électricité exclus.

### Vérification d’une décision et des erreurs

Pour 001, la déclaration situe le choc au 17 novembre, pendant la période de garantie de la police 001. Le devis du 18 novembre porte sur 1 850 €. L’observation visuelle de référence décrit un dommage latéral. Chaque élément se retrouve dans l’entrée structurée de l’arbitre. La clause C-01 porte sur la collision et C-05 sur la déduction de la franchise. La police indique 300 €, d’où 1 550 € proposés. Les cinq citations soutiennent les éléments de cette proposition lors de cette revue manuelle. Le modèle reçoit des observations et des extraits sous forme structurée. Le schéma de l’arbitre interdit l’ajout de pièces brutes.

Pour 003, le devis précède la déclaration de sept jours et son montant diffère de 7 950 €. Les deux règles citent la déclaration et le devis. À 0,8, le score dépasse le seuil de revue de 0,7. Le libellé final demande une vérification humaine.

Dans les perturbations, supprimer le devis de 001 produit une ingestion partielle, l’erreur `attachment_not_found` et une revue humaine. Une date illisible arrête le traitement à l’ingestion. La police inconnue du dossier de démonstration provoque une abstention sans citation. Ce dernier cas est compté séparément des quatre cas imposés. Les tests du backend et du service vision donnent 252 réussites et 5 tests spécifiques au système ignorés sur Windows.

### Fraude tabulaire et limites de mesure

Deux [variantes synthétiques supplémentaires](preuves/evaluation-variants.json) ont été créées après le développement des règles. Une collision déplacée au 16 novembre conserve la proposition de 1 550 €. Une déclaration déplacée au 27 novembre et ramenée à 8 500 € reste orientée en revue fraude. Les deux attentes ont été fixées avant exécution et vérifiées sans modifier les agents. Ces variations réutilisent les pièces des cas publics. Pour les rejouer, exécuter `python scripts/evaluate_variants.py`.

Le GradientBoostingClassifier emploie une séparation stratifiée de 10 794 dossiers d’entraînement, 2 313 de validation et 2 313 de test. Le seuil de 0,0783 est choisi sur validation. Parmi 138 fraudes étiquetées au test, 76 sont détectées et 62 manquées. Parmi les autres dossiers, 624 sont signalés et 1 551 correctement écartés. Précision 10,9 %, rappel 55,1 %, F1 0,181, précision moyenne 0,139 et ROC-AUC 0,704. Les faux positifs mobiliseraient un gestionnaire pour 624 dossiers. Les erreurs individuelles ne sont pas archivées dans le rapport agrégé. Le portail et l’API de décision n’utilisent pas ce modèle hors ligne.

Il manque une évaluation OCR et vision sur données annotées indépendantes, la mesure du soutien sémantique sur un échantillon aveugle, le comptage global des régénérations et une mesure des coûts cloud. Les quatre cas du jury mesurent la conformité du prototype. La fréquence réelle des fraudes et la qualité de décision en production ne peuvent pas en être déduites.
