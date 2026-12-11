# Limites, coût, latence et risques

Ce document répond à la ligne « limites, coût, latence et risques » de [SUBMISSION.md](SUBMISSION.md). Les chiffres viennent de :

- `python -m tools.evaluate_claims`, qui écrit `results/claims-evaluation.json` et `results/example-decision.json` ;
- `python -m tools.fraud_benchmark`, qui écrit `results/fraud-benchmark.json` ;
- `results/vehide-validation.json`, la mesure du détecteur de dommages ;
- `demo-results/scan.json`, le dossier 001 avec un devis scanné.

## Résultats mesurés

| Mesure | Valeur |
| --- | --- |
| Cas officiels conformes | 4 / 4 |
| Perturbations conformes | 9 / 9 |
| Décisions dont toutes les citations existent dans le registre | 100 % |
| Revue fraude : vrais positifs / faux positifs / faux négatifs | 3 / 0 / 0 (sur les 13 cas) |
| Latence, devis texte | 0,8 ms en moyenne, 1,3 ms au p95 (20 exécutions) |
| Latence, devis scanné avec OCR | environ 120 ms pour un dossier |
| Détecteur VehiDE classique, 40 photos tenues à part | 149 régions proposées pour 117 annotations ; 1 correspondance à IoU 0,30, 0 à IoU 0,50 |
| Détecteur YOLOv8n affiné, mêmes 40 photos | 47 régions proposées ; 33 correctes à IoU 0,30, 31 à IoU 0,50 (précision 0,66, rappel 0,27) |

Les latences dépendent de la machine. Relancer `python -m tools.evaluate_claims` avant la soutenance pour avoir les chiffres du jour.

## Les 9 perturbations testées

Elles sont rejouées sur une copie temporaire des données, et le dépôt n'est jamais modifié. Leurs attendus sont **fixés par l'équipe** d'après les clauses du contrat, pas par les organisateurs.

| Perturbation | Comportement attendu et obtenu |
| --- | --- |
| Devis retiré du dossier | Revue humaine, C-03 |
| Devis référencé mais absent du disque | Revue humaine, C-03 |
| Sinistre daté avant le début de la police | Non couvert, automatique, C-01 |
| Sinistre daté après le devis | Revue fraude, C-04 |
| Date de sinistre impossible (13e mois) | Revue humaine, entrée invalide |
| Seule photo du dossier illisible | Revue humaine, C-03, photo à redemander nommée ; score de fraude inchangé |
| Choc avant déclaré, dommage latéral gauche sur l'illustration et le devis | Revue humaine, C-01 ; score de fraude inchangé |
| Numéro de police inconnu | Revue humaine, police introuvable |
| Montant déclaré gonflé (4 000 € pour un devis de 1 850 €) | Revue fraude, C-04 |

Les tests automatiques correspondants sont dans `tests/test_perturbations.py`.

## Coût

- **Aucun appel à un service externe** : pas d'API payante, pas de LLM distant, aucune pièce ne quitte la machine.
- L'OCR (Tesseract via MuPDF) et le détecteur tournent en local, sur processeur.
- Coût marginal par dossier : le temps machine seulement, quelques millisecondes sans OCR et environ 0,1 seconde avec OCR.

## Score de fraude : faux positifs et faux négatifs

Le score est calculé par `vericlaim/fraud.py` à partir du registre de preuves. Il vaut 0,1 plus le poids de chaque règle déclenchée, plafonné à 0,95. Chaque règle déclenchée donne une phrase vérifiable et les `evidence_id` qui la justifient (`fraud.rules` dans le registre). Le dossier part en revue fraude à partir de 0,5. Il n'est jamais refusé pour ce motif.

| Règle | Poids | Se déclenche quand |
| --- | --- | --- |
| Devis antérieur au sinistre | 0,4 | la date du devis précède celle du sinistre |
| Écart de montant | 0,4 | déclaration et devis diffèrent de plus de 500 € et de plus de 25 % ; un montant déclaré à 0 signifie « non renseigné » et ne déclenche rien |
| Zone incohérente | 0,4 | la zone réparée sur le devis est incompatible avec la description du sinistre |
| Police récente | 0,2 | la police a commencé moins de 30 jours avant le sinistre ; ne suffit jamais seule |

Les poids sont fixés à la main : une seule contradiction suffit pour une revue, et le signal faible ne suffit pas. Les anomalies d'image ne sont pas des signaux de fraude ; elles mènent à une revue humaine.

### Mesure sur un banc d'essai synthétique

`python -m tools.fraud_benchmark` génère des dossiers à partir de **10 scénarios étiquetés par leur intention**, pas par les règles. Certains scénarios honnêtes déclenchent volontairement une règle, et certaines fraudes sont construites pour rester invisibles. Chaque dossier passe par le vrai pipeline. Le seuil est choisi sur 120 dossiers de réglage, puis mesuré une seule fois sur 240 dossiers de test générés avec une autre graine. Résultats dans `results/fraud-benchmark.json`.

| Sur les 240 dossiers de test (33 % de fraudes) | Seuil 0,5 (pipeline) | Seuil 0,3 (choisi par le réglage) |
| --- | --- | --- |
| Précision | 0,70 | 0,61 |
| Rappel | 0,68 | 0,83 |
| F1 | 0,69 | 0,71 |
| Dossiers honnêtes envoyés en revue fraude | 14 % | 26 % |
| VP / FP / FN / VN | 54 / 23 / 25 / 138 | 66 / 42 / 13 / 119 |

Le protocole choisit 0,3, qui maximise le F1 sur le réglage. Ce seuil envoie toutes les polices récentes en revue fraude, honnêtes comprises. Le pipeline garde 0,5, pour limiter les fausses alertes contre des assurés honnêtes. Ce choix a été fait après avoir vu les deux résultats : il est donc discutable, et les deux points sont rapportés.

**Faux positifs mesurés** au seuil 0,5 :

- un client qui déclare un montant estimé à la louche avant d'avoir le devis : 17 dossiers sur 18 ;
- un garage qui se trompe d'un ou deux jours sur la date du devis : 6 sur 6.

Ces dossiers ne sont jamais refusés : ils partent chez un gestionnaire, et la clause C-04 rappelle qu'un signal n'est pas une preuve.

**Faux négatifs mesurés** au seuil 0,5 :

- un devis falsifié mais cohérent avec la déclaration : 0 détecté sur 13, indétectable par ces règles ;
- un dommage antérieur assuré par une police toute récente : 0 sur 12, car la règle « police récente » seule reste sous le seuil.

Le banc reste synthétique : ses scénarios et leurs proportions ont été choisis par l'équipe. Il mesure le comportement des règles, pas leur performance sur de vrais dossiers. L'historique des sinistres n'est pas consulté.

## Limites connues

- **Vision sur photos réelles** : le détecteur classique n'est pas utilisable. Le YOLOv8n affiné (`tools/train_vehide_yolo.py`, environnement PyTorch séparé) est juste deux fois sur trois mais ne trouve qu'un dommage sur quatre. Aucun des deux ne participe à une décision ; leurs rectangles ne sont que des propositions à vérifier.
- **Cohérence des images** (`vericlaim/image_consistency.py`) : la zone de l'illustration SVG est comparée à celle de la déclaration et du devis. Une contradiction, ou une photo requise inexploitable, envoie le dossier en revue humaine, jamais en revue fraude, et ne modifie pas le score. Une vraie photo ne fournit que sa qualité ; sa zone et son dommage restent « indéterminés ».
- **Vocabulaire des zones** : des mots-clés français et anglais (avant, arrière, gauche, droite, portière, aile, pare-chocs…). Une description plus libre donne une zone « indéterminée », et donc aucune contradiction.
- **Jeu d'évaluation** : les 4 cas officiels servent à la fois à la démonstration et au test. Les 8 perturbations ajoutent de la variété, mais elles restent proches du dossier 001.
- **Devis** : un seul devis texte ou PDF par dossier. Le montant et la date doivent apparaître une seule fois dans un format attendu ; sinon le dossier part en revue.
- **Contrat** : 5 clauses synthétiques. La recherche de clauses est une correspondance directe par identifiant, pas une recherche sémantique.
- **Lettre de décision** : un projet de lettre est rédigé par `vericlaim/letter.py`, à partir de la décision et du registre seulement. C'est un modèle fixe, sans LLM, qui doit toujours être validé par un gestionnaire. Pour une revue fraude, il annonce des vérifications sans jamais accuser. Exemples dans `results/letters/`.
- **Non couvert** : audio, historique des sinistres, portail de revue humaine.

## Risques et garde-fous

| Risque | Garde-fou dans le prototype |
| --- | --- |
| Décision appuyée sur une preuve inventée | `validate_citations` rejette toute citation absente du registre (test `test_missing_citation_is_rejected`) |
| Arbitre influencé par une pièce brute | `decide` ne reçoit que le registre de preuves ; la décision est rejouée sans les fichiers sources (test `test_deductible_and_adjudication_without_source_files`) |
| Accusation de fraude automatique | Un score élevé mène à une revue, jamais à un refus |
| Pièce manquante ou illisible | Le dossier part en revue humaine avec la clause C-03, ou la pièce est marquée dans le registre |
| Fichier malveillant (chemin hors des données, SVG avec entités ou script) | Chemins limités au dossier de données, taille plafonnée, SVG jamais rendu |
| Données personnelles | Uniquement des données synthétiques et VehiDE ; aucune clé ni donnée client dans le dépôt |
