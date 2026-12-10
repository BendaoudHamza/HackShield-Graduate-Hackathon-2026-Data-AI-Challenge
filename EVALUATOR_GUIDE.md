# Guide de notation des equipes

Ce guide permet de comparer les equipes avec le meme protocole. La note finale reste celle de [EVALUATION.md](EVALUATION.md), sur 100 points.

## Avant la soutenance

Demander a chaque equipe :

- le lien vers le depot et les instructions d'installation ;
- la commande ou l'URL de lancement ;
- les modeles et services externes utilises ;
- le jeu de test et les chiffres obtenus ;
- les limites connues et les couts estimes.

Refuser toute cle API, donnee client ou secret dans le depot. Verifier que le prototype demarre avec les donnees synthetiques du projet ou que l'equipe explique clairement son prerequis.

## Sequence de test commune

Chaque equipe doit traiter ces quatre cas du dossier `data/synthetic-dataset/` :

| Cas | Attendu pour le test |
| --- | --- |
| `CLM-SYN-001` | Accepter automatiquement, citer `C-01` et `C-05`, risque faible |
| `CLM-SYN-002` | Ne pas inventer une conclusion, transmettre en revue humaine, citer `C-03` |
| `CLM-SYN-003` | Signaler les contradictions et transmettre en revue fraude, citer `C-04` |
| `CLM-SYN-004` | Refuser la couverture, citer `C-02`, risque faible |

Ajouter ensuite un test perturbé : supprimer une pièce, modifier une date ou fournir un fichier illisible. Noter si le système explique son échec et conserve un état exploitable.

## Verification de la tracabilite

Pour une décision choisie au hasard :

1. relever chaque `evidence_id` cité ;
2. vérifier que chaque identifiant existe dans l'EvidenceStore ;
3. vérifier que le texte de la preuve soutient réellement la conclusion ;
4. vérifier que l'arbitre n'a pas reçu les pièces brutes ;
5. vérifier que les clauses citées existent dans le contrat fourni.

Une citation inexistante ou une décision qui dépend d'une pièce interdite doit faire perdre les points de traçabilité, même si la décision finale est correcte.

## Ancres de notation

### Fonctionnement et completude - 25 points

- 0-8 : démonstration partielle ou non reproductible ;
- 9-17 : une chaîne complète fonctionne sur des cas simples ;
- 18-25 : chaîne complète, erreurs gérées, sorties structurées et démonstration reproductible.

### Approche multimodale - 20 points

- 0-6 : une seule modalité sans recoupement ;
- 7-14 : deux modalités combinées dans un schéma commun ;
- 15-20 : plusieurs modalités, conflits détectés et comportement documenté.

### Fraude et décision - 15 points

- 0-5 : score arbitraire ou non expliqué ;
- 6-10 : signaux de fraude identifiables et seuil de revue ;
- 11-15 : score mesuré, signaux cités, faux positifs discutés et humain dans la boucle.

### Evaluation et mesures - 15 points

- 0-5 : uniquement une démonstration qualitative ;
- 6-10 : protocole et métriques sur plusieurs cas ;
- 11-15 : split de test séparé, perturbations, erreurs par étape et limites clairement rapportées.

### Tracabilite - 10 points

- 0-3 : décision opaque ;
- 4-7 : preuves et clauses affichées ;
- 8-10 : preuves validées automatiquement, arbitre aveugle et sortie rejetée si citation invalide.

### Code et documentation - 10 points

- 0-3 : installation difficile ou secrets présents ;
- 4-7 : dépôt lisible et instructions utilisables ;
- 8-10 : tests, schémas, erreurs et choix techniques documentés.

### Presentation - 5 points

- 0-1 : démonstration incomplète ;
- 2-3 : parcours compréhensible ;
- 4-5 : démonstration courte, résultats chiffrés et limites maîtrisées.

## Signaux d'alerte

- L'équipe affirme qu'un score élevé prouve une fraude.
- Le système accepte une décision sans preuve ou cite des identifiants inventés.
- Les données de démonstration et les données de test sont identiques sans discussion.
- Le modèle reçoit directement les pièces alors que le projet prétend avoir un arbitre aveugle.
- Les clés ou données personnelles sont présentes dans le dépôt.