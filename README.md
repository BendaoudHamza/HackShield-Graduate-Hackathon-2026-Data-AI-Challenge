# VeriClaim Hackathon

VeriClaim est un prototype de tri et d'arbitrage de sinistres d'assurance. Le systeme recoit un dossier de sinistre automobile et produit une decision traceable, un score de risque de fraude et un projet de lettre.

Ce depot est le kit de depart des equipes. Il contient le sujet, le perimetre recommande, les contrats d'echange, un dossier de demonstration et la grille d'evaluation.

## Demarrage rapide

1. Lire [BRIEF.md](BRIEF.md), puis choisir un niveau d'ambition.
2. Prendre connaissance du contrat [contracts/evidence-store.schema.json](contracts/evidence-store.schema.json).
3. Executer la chaine sur [data/sample-claim](data/sample-claim/).
4. Mesurer le resultat avec [EVALUATION.md](EVALUATION.md).
5. Pour noter les equipes, suivre [EVALUATOR_GUIDE.md](EVALUATOR_GUIDE.md).
6. Completer [SUBMISSION.md](SUBMISSION.md) avant la soutenance.
7. Pour le workflow des branches et les acces directs, suivre [COLLABORATION.md](COLLABORATION.md).
8. Pour les resultats et metriques a fournir, suivre [RESULTS_EXPECTATIONS.md](RESULTS_EXPECTATIONS.md).

## Travail demande aux equipes

Construire un prototype qui transforme un dossier de sinistre automobile en decision exploitable et verifiable.

Le prototype doit au minimum :

- recevoir et valider un dossier de sinistre ;
- analyser au moins deux modalites, par exemple formulaire + image ou formulaire + document ;
- produire des conclusions structurees dans l'EvidenceStore ;
- rechercher les clauses pertinentes du contrat et citer les preuves utilisees ;
- calculer un score de risque de fraude avec des signaux explicables ;
- prendre une decision ou orienter le dossier vers une revue humaine ;
- gerer au moins un fichier manquant, une information contradictoire ou une sortie invalide ;
- fournir une demonstration, des tests et des mesures ;
- documenter les choix techniques, les limites, la latence et le cout estime.

Les equipes peuvent choisir le niveau de base, intermediaire ou avance decrit dans [BRIEF.md](BRIEF.md). Elles doivent privilegier une chaine complete et mesuree plutot qu'une couverture superficielle de toutes les modalites.

## Dataset principal recommande

Le projet recommande **VehiDE** pour l'analyse des dommages automobiles. Il contient environ 13 945 photos haute resolution et plus de 32 000 instances annotees. La page du dataset indique une licence Apache 2.0. Les instructions de telechargement reproductibles sont dans [data/vehide/README.md](data/vehide/README.md).

Les images ne sont pas incluses dans GitHub en raison de leur taille ; chaque equipe les telecharge localement.

Le pack de cas synthetiques inclut aussi des declarations, polices, clauses de contrat et resultats attendus pour tester le flux complet : [data/synthetic-dataset/README.md](data/synthetic-dataset/README.md).



## Principes non negociables

- Les donnees de demonstration sont synthetiques : ne jamais deposer de donnees personnelles reelles.
- L'arbitre ne lit que l'EvidenceStore, jamais les pieces brutes.
- Toute affirmation de decision doit citer un `evidence_id` existant.
- Une sortie invalide doit etre rejetee explicitement et rester observable.
- Les secrets restent dans un fichier `.env` local et ne sont jamais commites.

## Structure

```text
BRIEF.md                 Sujet et objectifs
ARCHITECTURE.md          Architecture cible et flux de demo
DATASETS.md              Donnees autorisees et regles de confidentialite
EVALUATION.md            Mesures et grille de notation
SUBMISSION.md            Checklist de rendu des equipes
EVALUATOR_GUIDE.md       Procedure de notation commune
contracts/               Contrats JSON de l'interface entre agents
data/sample-claim/       Dossier synthetique de demonstration
data/synthetic-dataset/  Cas, polices et contrat synthetiques
data/vehide/             Instructions pour le dataset image principal
```

## Services optionnels

Une implementation locale est acceptable. Les services suivants sont facultatifs : un fournisseur LLM, Supabase pour la persistance et Langfuse pour la tracabilite. Les equipes doivent documenter leurs choix et les limites de leur prototype.

## Licence des donnees

Chaque equipe doit verifier la licence des jeux de donnees externes utilises et l'indiquer dans sa presentation. Le dossier `data/sample-claim` est synthetique et fourni uniquement pour la demonstration.
## Frontend VeriClaim

Depuis la racine du dépôt, installez les dépendances et lancez FastAPI.

```bash
python3 -m venv /tmp/vericlaim-venv
source /tmp/vericlaim-venv/bin/activate
pip install -r requirements.txt
uvicorn backend.main:app --host 127.0.0.1 --port 8001
```

Ouvrez [le tableau de bord](http://127.0.0.1:8001/frontend/) et choisissez
**Upload claim**. Configurez `GEMINI_API_KEY` et `GROQ_API_KEY` dans
l'environnement du serveur ou dans un fichier privé chargé avec
`uvicorn --env-file /chemin/vers/le/fichier backend.main:app`.

L'API `POST /api/claims/analyze` accepte un formulaire multipart avec
`claim_file` (un objet JSON comme une entrée de
`data/synthetic-dataset/claims.json`), `estimate` (PDF texte ou TXT avec
un total en euros) et jusqu'à trois fichiers `photos` (JPEG, PNG ou WebP).
Les pièces jointes référencées dans le JSON doivent être envoyées séparément.
Le serveur renvoie la décision, la franchise appliquée le cas échéant,
les alertes et l'EvidenceStore. Le catalogue et les règles de couverture
sont ceux de la police auto synthétique fournie.

Gemini reçoit les photos redimensionnées et renvoie ses observations.
Groq reçoit les clauses locales sélectionnées et le résumé de la règle
pour rédiger une note sourcée. Le score est un indicateur heuristique
de contradiction entre le montant déclaré et le devis, sur une échelle
de 0 à 100 dans l'interface. Il ne représente pas une probabilité de fraude.
Les pièces manquantes ou illisibles peuvent déclencher une revue humaine.
Une panne de Groq laisse l'explication déterministe disponible.

Le tableau de bord affiche les résultats attendus des quatre dossiers
synthétiques et une décision de démonstration liée à l'EvidenceStore fourni.
Il permet de rechercher les dossiers, filtrer les décisions et consulter les
preuves, documents et clauses disponibles.

Pour ouvrir un résultat produit par un autre service, utilisez **Import result**.
Le fichier JSON doit contenir un objet `result` au format de
`data/synthetic-dataset/expected-results.json` (une entrée) et un objet
`evidence_store` au format de `contracts/evidence-store.schema.json`.
Les deux objets doivent avoir le même `claim_id`, distinct des dossiers
déjà affichés. Un champ `result.explanation` facultatif permet d'afficher
la justification de la décision. Les imports restent en mémoire dans
l'onglet jusqu'au rechargement.

### Vérification reproductible

Dans **Upload claim**, sélectionnez **Load example files**, puis **Analyze claim**.
Avec Gemini configuré, le démo charge aussi deux illustrations de dommages.
Le cas complet donne une couverture de 1 550 € après franchise, avec un score de
0/100. Retirez le devis pour vérifier la revue humaine, ou remplacez le montant
déclaré par 9 800 € dans une copie du JSON pour vérifier la revue fraude.

```bash
python -m unittest discover -s tests -v
```

Ce test exécute les quatre cas synthétiques et des perturbations par API, avec
les fournisseurs simulés pour rendre les résultats reproductibles. Les cas
couvrent deux décisions automatiques et deux revues. Ce jeu de quatre dossiers
a servi au développement et ne permet pas de mesurer la performance réelle
de détection de fraude. Les dossiers analysés sont conservés dans l'onglet
jusqu'au rechargement.
