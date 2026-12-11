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

## Lancement DeepVision avec MongoDB

Prérequis : Python 3.12 et Docker Desktop. Copier `.env.example` vers `.env` uniquement pour une configuration locale privée ; ne jamais commiter `.env`.

```powershell
docker compose up -d mongodb
.\.venv\Scripts\python.exe -m pip install -e ".[test]"
.\.venv\Scripts\python.exe -m uvicorn backend.api.main:app --reload
```

Configuration locale par défaut : `mongodb://localhost:27017`, base `deepvision`. MongoDB Compass peut utiliser la même URI. Pour Atlas, remplacer uniquement `MONGODB_URI` dans `.env`; les identifiants ne doivent jamais apparaître dans Git.

Le frontend Vite local est autorisé par défaut depuis `http://localhost:5173` et `http://127.0.0.1:5173`. Pour une autre origine, définir exactement `CORS_ALLOWED_ORIGINS` (liste séparée par des virgules). Les routes de revue exigent `x-review-token` et `x-reviewer-id`; le `reviewer_id` du corps doit correspondre à l’en-tête authentifié.

La base du Compose est publiée uniquement sur `127.0.0.1`. Les pièces brutes ne sont pas stockées dans MongoDB. Arrêt du service :

```powershell
docker compose down
```

## OpenAI — test minimal

La configuration privée est lue depuis `.env`. L’endpoint est fixé à `https://api.openai.com/v1`; ne jamais écrire ni afficher `OPENAI_API_KEY`. Après installation des dépendances, un seul appel économique et structuré peut valider l’intégration :

```powershell
.\.venv\Scripts\python.exe scripts\openai_smoke_test.py
```

Le routage, les budgets et les limites sont documentés dans [docs/OPENAI_INTEGRATION.md](docs/OPENAI_INTEGRATION.md). Aucun benchmark massif n’est lancé par cette commande.

## État du Sprint 4

Le flux est orchestré par LangGraph : analyse, RAG contractuel, fraude, cohérence, Blind Arbiter, validation du schéma AXA, Citation Firewall et persistance MongoDB. Dossiers, uploads sécurisés, traitement, statut, EvidenceStore, événements, résultats, relations, fraude, clauses, décision, lettre, revue humaine, historique, artefacts et métriques sont opérationnels. Aucune route publiée ne reste volontairement en HTTP 501.

Les agents Formulaire, Document, Vision et Audio sont intégrés au graphe. L'agent Audio reste inactif tant qu'OpenAI n'est pas configuré (`DEEPVISION_AI_ENABLED`, `OPENAI_API_KEY`, `OPENAI_MODEL_AUDIO`) : il est alors marqué indisponible, sans effet sur la décision. Les pièces uploadées sont résolues depuis leurs métadonnées MongoDB avec contrôle du dossier, du chemin, de la taille et du SHA-256 avant analyse.

Lancement complet (API + interface, revue humaine active) :

La revue humaine exige le même secret `REVIEW_API_TOKEN` dans l'API et dans le serveur Next.js. L'API le lit **uniquement** dans les variables d'environnement du processus (pas dans `.env`). Le bloc ci-dessous génère un secret en mémoire, lance les deux serveurs qui en héritent, puis l'efface de la session. Ne jamais afficher, journaliser ni commiter ce secret.

```powershell
docker compose up -d mongodb
cd frontend; npm ci; cd ..
$bytes = New-Object byte[] 32
[Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
$env:REVIEW_API_TOKEN = [Convert]::ToBase64String($bytes)
$env:REVIEWER_ID = "reviewer-demo"
$env:VERICLAIM_API_URL = "http://127.0.0.1:8000"
Start-Process -FilePath ".\.venv\Scripts\python.exe" -ArgumentList "-m","uvicorn","backend.api.main:app","--host","127.0.0.1","--port","8000"
Start-Process -FilePath "npm.cmd" -ArgumentList "run","dev","--","--port","3001","--hostname","127.0.0.1" -WorkingDirectory ".\frontend"
Remove-Item Env:REVIEW_API_TOKEN
```

L'interface est disponible sur `http://127.0.0.1:3001` (revue humaine : `/review`). Respecter ce port : par sécurité (protection contre le DNS rebinding), le proxy de revue n'accepte par défaut que les hôtes `127.0.0.1:3001` et `localhost:3001`. Pour un autre port, définir aussi `REVIEW_ALLOWED_HOSTS` (liste `hôte:port` séparée par des virgules) avant le lancement de Next.js ; sinon les routes de revue répondent 403. `--hostname 127.0.0.1` évite d'exposer le serveur de développement au réseau local. Sans `REVIEW_API_TOKEN`, l'interface fonctionne mais la page de revue indique que le jeton n'est pas configuré et désactive les actions. Les polices utilisent des fallbacks système et ne nécessitent aucun accès à Google Fonts.

## Licence des donnees

Chaque equipe doit verifier la licence des jeux de donnees externes utilises et l'indiquer dans sa presentation. Le dossier `data/sample-claim` est synthetique et fourni uniquement pour la demonstration.
